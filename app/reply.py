"""Việc "trả lời": phân loại, chọn câu mẫu hoặc soạn, rồi để người duyệt hay tự gửi."""

import logging
import re
from datetime import timedelta
from pathlib import Path

import yaml
from sqlalchemy import select, update
from sqlalchemy.orm import sessionmaker

from app import answers, comments, flow, guard, knowledge, leads, learn, notify, outbox, stages
from app.ai import AiTemporary, AiUnavailable, Brain
from app.ingest import ERASE_NOTE
from app.meta.media import fetch_image
from app.meta.send import send_private_reply, send_text
from app.models import Contact, Conversation, Draft, Job, Message, MissingQuestion, Page, StageEvent, utcnow
from app.policy import VIETNAM, off_hours, refusal
from app.textutil import DISCLOSURE, drop_last_question, mask_pii, needs_human_topic, opt_out_level, soften, wrong_phone

log = logging.getLogger("hi1.reply")
HANDED = "Đã chuyển Merchant: nhân viên Merchant trả lời."
NOT_IN_KNOWLEDGE = "Dạ em ghi nhận câu hỏi ạ. Em kiểm tra và báo lại mình sau nhé."
STUCK_AFTER = timedelta(minutes=5)
AI_RETRY_DELAYS = (30, 120, 300)  # giây; hết lượt thì chuyển người


def stage_guide(path: str, stage: str, offer: str = "") -> str:
    try:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        text = yaml.safe_dump(data["giai_doan"].get(stage) or {}, allow_unicode=True, width=1000)
        if offer.strip():
            return text.replace("{uu_dai}", offer.strip())
        # Chưa có ưu đãi: bỏ mọi dòng nhắc tới nó để model không tự điền.
        return "".join(line for line in text.splitlines(True)
                       if "{uu_dai}" not in line and "ưu đãi" not in line.lower())
    except (OSError, KeyError, TypeError, yaml.YAMLError):
        return ""


def claim_job(sessions: sessionmaker) -> tuple[int, str, dict, int] | None:
    with sessions() as session:
        session.execute(update(Job).where(Job.status == "running", Job.run_at < utcnow() - STUCK_AFTER)
                        .values(status="pending"))
        job = session.scalar(select(Job).where(Job.status == "pending", Job.run_at <= utcnow())
                             .order_by(Job.run_at).limit(1).with_for_update(skip_locked=True))
        if job is None:
            session.commit()
            return None
        job.status, job.run_at, job.attempts = "running", utcnow(), job.attempts + 1
        session.commit()
        return job.id, job.kind, job.payload, job.attempts


def run_one(sessions: sessionmaker, settings, brain: Brain, sender=send_text,
            fetch=fetch_image, private_sender=send_private_reply) -> bool:
    claimed = claim_job(sessions)
    if claimed is None:
        return False
    job_id, kind, payload, attempts = claimed
    if kind == "bao_merchant":
        notify.run_job(sessions, settings, job_id, payload["handoff_id"])
        return True
    if kind == "lay_lead":
        leads.run_job(sessions, settings, job_id, payload)
        return True
    if kind == "gui_lai":
        outbox.run_retry(sessions, settings, job_id, payload, sender)
        return True
    if kind == "binh_luan":
        comments.run_job(sessions, settings, brain, job_id, payload["comment_pk"], attempts, private_sender)
        return True
    conversation_id = payload["conversation_id"]
    status = "done"
    try:
        respond(sessions, settings, brain, conversation_id, sender, fetch,
                last_try=attempts > len(AI_RETRY_DELAYS))
    except AiTemporary as exc:
        log.warning("Việc %s: %s, thử lại sau", job_id, exc)
        retry_later(sessions, job_id, conversation_id, AI_RETRY_DELAYS[attempts - 1])
        return True
    except Exception as exc:  # không để một hội thoại hỏng chặn hàng đợi
        log.error("Việc %s lỗi %s", job_id, type(exc).__name__)
        status = "failed"
        flag(sessions, conversation_id, "Agent gặp lỗi khi xử lý, cần người trả lời.")
    with sessions() as session:
        session.get(Job, job_id).status = status
        session.commit()
    return True


def retry_later(sessions: sessionmaker, job_id: int, conversation_id: int, delay: int) -> None:
    with sessions() as session:
        job = session.get(Job, job_id)
        # Khách nhắn thêm trong lúc chờ thì đã có việc mới lo cả hội thoại.
        newer = any(j.payload.get("conversation_id") == conversation_id for j in session.scalars(
            select(Job).where(Job.kind == "tra_loi", Job.status == "pending")))
        job.status, job.run_at = "done" if newer else "pending", utcnow() + timedelta(seconds=delay)
        session.commit()


def flag(sessions: sessionmaker, conversation_id: int, note: str) -> None:
    with sessions() as session:
        conversation = session.get(Conversation, conversation_id)
        conversation.needs_human, conversation.note = True, note
        session.commit()


def can_auto(fields: dict, page: Page, settings) -> bool:
    """Câu mẫu đã bật, hoặc câu soạn an toàn khi Page cho tự gửi mặc định. Dựa vào câu mới học thì chờ người."""
    if fields["needs_human"] or any(s.startswith(learn.PREFIX) for s in fields["sources"]):
        return False
    if fields["kind"] == "faq":
        return True
    return (page.autonomy_level == "tu_gui_mac_dinh" and bool(fields["sources"])
            and fields["confidence"] >= settings.auto_confidence)


def compose(sessions, settings, brain, conversation_id, page, stage, history, docs, question, result) -> dict:
    """Câu mẫu đã duyệt nếu khớp, không thì nhờ model soạn từ kho."""
    human = result.needs_human or needs_human_topic(question)
    faq = next((d for d in docs if d.id == result.faq_id and d.answer), None)
    first_reply = not any(direction == "out" for direction, _ in history)
    if (faq and faq.auto and faq.id in page.auto_groups and not human
            and result.confidence >= settings.auto_confidence
            and not needs_human_topic(faq.answer)):
        fields = {"text": (DISCLOSURE if first_reply else "") + faq.answer, "kind": "faq",
                  "sources": [faq.id], "needs_human": False, "confidence": result.confidence,
                  "reason": "Câu mẫu đã duyệt."}
    else:
        with sessions() as session:
            samples = learn.samples_for(session, question)
        reply = brain.draft(history, knowledge.select_docs(docs, question),
                            stage_guide(settings.playbook_path, stage, settings.offer_text),
                            **({"samples": samples} if samples else {}))
        known = {d.id for d in docs}
        # Ghi mọi câu mẫu đã đưa, kể cả khi model không nhắc: người duyệt thấy, và can_auto chặn tự gửi.
        sources = [s for s in reply.sources if s in known] + [d.id for d in samples]
        human = human or reply.needs_human or not reply.in_knowledge or bool(reply.thieu.strip()) \
            or needs_human_topic(reply.text)
        text = reply.text if reply.in_knowledge else NOT_IN_KNOWLEDGE
        fields = {"text": (DISCLOSURE if first_reply else "") + text, "kind": "ai",
                  "sources": sources, "needs_human": human, "confidence": reply.confidence,
                  "reason": reply.reason}
        missing = reply.thieu.strip() if reply.in_knowledge else question
        if missing:
            with sessions() as session:
                session.add(MissingQuestion(conversation_id=conversation_id, question=mask_pii(missing)))
                session.commit()
    fields["confidence"] = min(max(float(fields["confidence"]), 0), 1)
    if page.auto_flow:  # luôn có lối gặp người
        fields["quick_replies"] = [[flow.load(settings.flow_path)["nut_nhan_vien"], "NHAN_VIEN"]]
    return fields


def staff_took_over(sessions, contact: Contact) -> bool:
    """Nhân viên đã nhắn khách từ lúc chuyển Merchant: agent không nói chen."""
    with sessions() as session:
        handed = session.scalar(select(StageEvent.at).where(
            StageEvent.contact_id == contact.id, StageEvent.to_stage == "da_chuyen_merchant")
            .order_by(StageEvent.at.desc()).limit(1))
        said = select(Message.id).join(Conversation, Message.conversation_id == Conversation.id).where(
            Conversation.contact_id == contact.id, Message.direction == "out", Message.sent_by == "page")
        return session.scalar((said.where(Message.created_at >= handed) if handed else said).limit(1)) is not None


def answer_after_handoff(sessions, settings, brain, conversation_id: int, page: Page, trailing: list, history: list,
                         docs: list, sender, waiting: bool, last_try: bool = True) -> None:
    """Đã chuyển Merchant mà khách hỏi thêm (Khanni, 31/12/2026): trả lời câu đã có lời duyệt, không hỏi hay kéo gì.

    Câu khác thì soạn để người duyệt và nhắn khách là nhân viên sẽ trả lời. Hội thoại đã gắn cờ chờ người từ trước;
    chỉ gỡ cờ khi agent đã trả lời xong.
    """
    last, question = trailing[-1], "\n".join(m.text for m in trailing)
    turn = flow.Turn(sessions, settings, brain, conversation_id, last.id, sender, save_draft)
    turn.after_handoff = True
    payloads = {m.payload for m in trailing if m.payload}
    said = "\n".join(m.text for m in trailing if not m.payload and not m.text.startswith("[Đính kèm"))
    if "NHAN_VIEN" in payloads or opt_out_level(said):
        return

    def promise():
        hold(sessions, settings, conversation_id, last.id, sender, turn.words["cho_nhan_vien"], after_handoff=True)

    papers, topics, result = turn.words["ho_so"], [], None
    answered = (turn.contact().facts or {}).get("da_giai_dap") or []
    text, buttons = "", []
    if "HS:xem" in payloads:
        text = papers["danh_sach"]
    elif not said or re.fullmatch(r"[\s+\d().-]+", said):
        return
    else:
        try:
            result = flow.settle(brain.classify(history, docs), settings)
        except AiUnavailable as exc:
            if not isinstance(exc, AiTemporary) or last_try:
                promise()
            raise
        if result.khong_muon:
            turn.remember(flow_off="khong_muon")
            return
        topics = flow.topics_of(result, said, settings)
        asks = bool(topics or result.la_cau_hoi or result.needs_human or "?" in said)
        if result.gap_nhan_vien or result.category in ("spam", "nguoi_mua"):  # người trả lời, nhưng khách phải được báo
            if asks or result.gap_nhan_vien:
                promise()
            return
        if not asks:
            return
        text = flow.approved(turn.words, topics, answered)
        buttons = [papers["nut_xem"]] if "thu_tuc" in topics else []
    if text:
        if not turn.send(turn.fill(text), flow.with_staff(turn.script, buttons)):
            if topics:
                turn.remember(da_giai_dap=list(dict.fromkeys([*answered, *topics])))
            unflag(sessions, conversation_id, waiting)
        return
    try:
        fields = compose(sessions, settings, brain, conversation_id, page, "da_chuyen_merchant", history, docs,
                         question, result)
    except AiUnavailable as exc:
        if not isinstance(exc, AiTemporary) or last_try:
            promise()
        raise
    fields["text"] = drop_last_question(fields["text"])  # đã xong phễu, không dẫn hỏi nữa
    fields["needs_human"] = fields["needs_human"] or bool(topics)  # phí chi tiết, hợp đồng, hỏi lại điều đã đáp
    draft_id = save_draft(sessions, conversation_id, last.id, fields)
    if draft_id is None:
        return
    if can_auto(fields, page, settings):
        error = outbox.deliver(sessions, settings, draft_id, sender=sender, after_handoff=True)
        if not error:
            unflag(sessions, conversation_id, waiting)
        if error in ("", outbox.SUPERSEDED, outbox.RETRYING):
            return
    promise()


def drop_second_intro(sessions, conversation_id: int) -> None:
    """Bản soạn chờ duyệt có lời giới thiệu, mà câu hẹn vừa gửi đã giới thiệu rồi: bỏ lời ở bản soạn."""
    with sessions() as session:
        said = session.scalar(select(Message.id).where(
            Message.conversation_id == conversation_id, Message.direction == "out", Message.sent_by != "meta",
            Message.text.contains(DISCLOSURE.strip()[3:])).limit(1))
        if said is None:
            return
        for draft in session.scalars(select(Draft).where(
                Draft.conversation_id == conversation_id, Draft.status == "cho_duyet").with_for_update()):
            draft.text = draft.text.removeprefix(DISCLOSURE)
        session.commit()


def unflag(sessions, conversation_id: int, waiting: bool) -> None:
    """Gỡ cờ do chính lượt này gắn. waiting: trước đó đã có việc chờ người thì giữ nguyên."""
    if waiting:
        return
    with sessions() as session:
        conversation = session.get(Conversation, conversation_id, with_for_update=True)
        if conversation.note == HANDED:
            conversation.needs_human, conversation.note = False, ""
        session.commit()


def respond(sessions, settings, brain: Brain, conversation_id: int, sender=send_text,
            fetch=fetch_image, last_try: bool = True) -> None:
    with sessions() as session:
        conversation = session.get(Conversation, conversation_id)
        contact = session.get(Contact, conversation.contact_id)
        page = session.get(Page, contact.page_id)
        messages = list(session.scalars(select(Message).where(Message.conversation_id == conversation_id)
                                        .order_by(Message.created_at.desc(), Message.id.desc()).limit(12)))[::-1]
    if contact.opted_out_at or not messages or messages[-1].direction != "in":
        return
    if (contact.facts or {}).get("yeu_cau_xoa"):
        flag(sessions, conversation_id, ERASE_NOTE)
        return
    last = messages[-1]
    with sessions() as session:
        tried = session.scalar(select(Draft.id).where(
            Draft.conversation_id == conversation_id, Draft.in_reply_to == last.id,
            Draft.status.in_(("dang_gui", "loi_gui"))).limit(1))
    if tried:  # việc chạy lại sau sự cố: không gửi lần hai
        flag(sessions, conversation_id, outbox.UNSURE)
        return
    trailing = []
    for message in reversed(messages):
        if message.direction != "in":
            break
        trailing.insert(0, message)
    question = "\n".join(m.text for m in trailing)
    # Tin tự động của Meta không tính là agent đã trả lời, nên agent vẫn tự giới thiệu là trợ lý tự động.
    history = [("meta" if m.sent_by == "meta" else m.direction, mask_pii(m.text)) for m in messages]
    today = utcnow().astimezone(VIETNAM).date()
    with sessions() as session:
        docs = answers.load(session, Path(settings.knowledge_dir), today)
    flow_off = (contact.facts or {}).get("flow_off")
    if contact.stage == "da_chuyen_merchant":
        flag(sessions, conversation_id, HANDED)
        if page.auto_flow and not page.auto_send_paused and not flow_off and not staff_took_over(sessions, contact):
            try:
                answer_after_handoff(sessions, settings, brain, conversation_id, page, trailing, history, docs, sender,
                                     conversation.needs_human, last_try)
            except AiUnavailable as exc:
                if isinstance(exc, AiTemporary) and not last_try:
                    raise
        return
    in_flow = (page.auto_flow and not page.auto_send_paused and not flow_off
               and contact.category in ("chua_phan_loai", "nha_ban"))

    def classify():
        result = flow.settle(brain.classify(history, docs), settings)
        with sessions() as session:
            row = session.get(Contact, contact.id, with_for_update=True)
            if row.erased_at:
                return result
            if result.category != "chua_ro" and row.category == "chua_phan_loai":
                row.category = result.category
            if not in_flow:
                stages.apply_facts(session, row, result)
            session.commit()
        return result

    try:
        if in_flow:
            def answer(result):
                stage = turn.contact().stage
                return compose(sessions, settings, brain, conversation_id, page, stage, history, docs,
                               question, result), mask_pii(question)

            first = not any(direction == "out" for direction, _ in history)
            turn = flow.Turn(sessions, settings, brain, conversation_id, last.id, sender, save_draft, first,
                             last_try)
            if flow.run(turn, trailing, classify, answer, lambda f: can_auto(f, page, settings),
                        fetch) == "cho_nguoi":
                hold(sessions, settings, conversation_id, last.id, sender, turn.hold_text)
                drop_second_intro(sessions, conversation_id)
            return
        if any(m.payload == "NHAN_VIEN" for m in trailing):
            flag(sessions, conversation_id, "Khách muốn gặp nhân viên.")
            return
        if opt_out_level(last.text) == "mo_ho":
            flag(sessions, conversation_id, "Câu có thể là từ chối. Người đọc rồi quyết định.")
            return
        # Agent vừa xin số lúc chuyển nhân viên và chưa có ai khác nhắn xen vào.
        previous = next((m for m in reversed(messages) if m.direction == "out"), None)
        awaited = bool(page.auto_flow and not page.auto_send_paused and contact.phone_enc and previous
                       and phone_asked(settings, contact, previous.text))
        turn = flow.Turn(sessions, settings, brain, conversation_id, last.id, sender, save_draft)
        if (page.auto_flow and not page.auto_send_paused and not contact.phone_enc and previous
                and phone_asked(settings, contact, previous.text)
                and all(re.fullmatch(r"[\s+\d().-]+", m.text) for m in trailing)):
            turn.bad_phone = wrong_phone(question, asked=True)
            if turn.bad_phone:
                turn.recheck_phone()
                return
        if awaited and all(m.payload == "PHONE" or re.fullmatch(r"[\s+\d().-]+", m.text) for m in trailing):
            turn.ticket()
            turn.got_phone()
            return
        result = classify()
        with sessions() as session:
            row = session.get(Contact, contact.id)
            if row.opted_out_at:
                return
            category, stage = row.category, row.stage
            if (page.auto_flow and not page.auto_send_paused and not result.khong_muon
                    and category in ("nha_ban", "chua_phan_loai")):
                # Agent đã thôi hỏi (nhân viên đang nói chuyện) mà khách cho số: vẫn báo Merchant.
                row = session.get(Contact, contact.id, with_for_update=True)
                flow.sync_ticket(session, row, flow.load(settings.flow_path))
                session.commit()
        if category == "spam":
            return
        if category == "nguoi_mua":
            flag(sessions, conversation_id, "Người mua: chuyển CSKH.")
            return
        if awaited and not (result.khong_muon or result.la_cau_hoi or result.needs_human):
            turn.got_phone()
            return
        fields = compose(sessions, settings, brain, conversation_id, page, stage, history, docs, question,
                         result)
    except AiUnavailable as exc:
        if isinstance(exc, AiTemporary) and not last_try:
            raise
        flag(sessions, conversation_id, str(exc))
        hold(sessions, settings, conversation_id, last.id, sender)
        return

    draft_id = save_draft(sessions, conversation_id, last.id, fields)
    if draft_id is None:
        return
    # Khách đã xin gặp người hay đang bực: từ đó không tự gửi nữa.
    auto = not (page.auto_flow and flow_off) and can_auto(fields, page, settings)
    if auto and outbox.deliver(sessions, settings, draft_id, sender=sender) in (
            "", outbox.SUPERSEDED, outbox.RETRYING):
        return
    flag(sessions, conversation_id, "Cần người trả lời." if fields["needs_human"] else "Chờ duyệt.")
    if fields["needs_human"]:
        hold(sessions, settings, conversation_id, last.id, sender)


def phone_asked(settings, contact: Contact, said: str) -> bool:
    """Tin gần nhất của Hi1 là câu agent xin số lúc chuyển nhân viên, hoặc báo số gõ sai."""
    script = flow.load(settings.flow_path)
    lines = (script["xin_so_khi_chuyen"], script["so_sai"]["gui_lai"], script["so_sai"]["chuyen"])
    return ((contact.facts or {}).get("asked") in (flow.ASK_PHONE, flow.PHONE_AGAIN)
            and any(line in said for line in lines))


def save_draft(sessions, conversation_id: int, last_id: int, fields: dict) -> int | None:
    """Lưu bản soạn, trừ khi trong lúc soạn đã có tin mới hoặc người đó đã từ chối."""
    with sessions() as session:
        conversation = session.get(Conversation, conversation_id, with_for_update=True)
        contact = session.get(Contact, conversation.contact_id)
        newest = session.scalar(select(Message.id).where(Message.conversation_id == conversation_id)
                                .order_by(Message.created_at.desc(), Message.id.desc()).limit(1))
        if contact.opted_out_at or newest != last_id:
            return None
        fields = fields | {"text": soften(fields["text"])}
        draft = Draft(conversation_id=conversation_id, in_reply_to=last_id, **fields)
        session.add(draft)
        session.commit()
        return draft.id


def hold(sessions, settings, conversation_id: int, last_id: int, sender, wording: str = "",
         after_handoff: bool = False) -> None:
    """Câu hỏi phải chờ người: gửi ngay một câu hẹn. Bản soạn chính vẫn chờ duyệt.

    Ngoài giờ tối đa một lần mỗi đêm. Trong giờ chỉ gửi ở Page chạy phễu, khi agent còn đang dẫn, mỗi giờ một lần.
    """
    now = utcnow()
    night = off_hours(now, settings.review_hour_start, settings.review_hour_end)
    with sessions() as session:
        conversation = session.get(Conversation, conversation_id, with_for_update=True)
        contact = session.get(Contact, conversation.contact_id)
        page = session.get(Page, contact.page_id)
        in_flow = page.auto_flow and not (contact.facts or {}).get("flow_off")
        text = (settings.holding_message if night else "") or (settings.holding_message_flow if in_flow else "")
        if not text:  # để trống trong cấu hình là tắt câu hẹn
            return
        if in_flow and wording:
            text = wording
        if settings.block_repeats and guard.repeats(session, conversation_id, text):
            return  # khách vừa nhận đúng câu này
        if conversation.held_at and now - conversation.held_at < timedelta(hours=16 if night else 1):
            return
        if refusal(contact, conversation, page, auto=True, now=now, flow=in_flow, after_handoff=after_handoff):
            return
        if in_flow and not session.scalar(select(Message.id).where(
                Message.conversation_id == conversation_id, Message.direction == "out",
                Message.sent_by != "meta").limit(1)):
            text = f"{flow.load(settings.flow_path)['chao']} {text}"
        conversation.held_at = now
        draft = Draft(conversation_id=conversation_id, in_reply_to=last_id, text=soften(text),
                      kind="hen", needs_human=False, reason="Câu hẹn trong lúc chờ nhân viên.")
        session.add(draft)
        session.commit()
        draft_id = draft.id
    if outbox.deliver(sessions, settings, draft_id, sender=sender,
                      after_handoff=after_handoff) == outbox.SUPERSEDED:
        with sessions() as session:  # chưa gửi được câu hẹn thì lần sau vẫn gửi
            session.get(Conversation, conversation_id).held_at = None
            session.commit()
