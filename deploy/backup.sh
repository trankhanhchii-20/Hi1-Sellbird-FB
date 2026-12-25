#!/usr/bin/env bash
# Sao lưu Postgres mỗi ngày, mã hóa rồi mới ghi ra đĩa.
#   backup.sh          chạy mãi (dịch vụ "backup"): mỗi giờ xem hôm nay đã có bản nào chưa, hỏng thì giờ sau làm lại
#   backup.sh now      làm ngay một bản
#   backup.sh restore <tệp>   nạp một bản vào cơ sở dữ liệu PGDATABASE (phải đang trống)
# Biến môi trường: PGHOST, PGUSER, PGPASSWORD, PGDATABASE, BACKUP_PASSPHRASE.
set -euo pipefail
umask 077
dir=${BACKUP_DIR:-/backups}
keep_days=${BACKUP_KEEP_DAYS:-30}
: "${BACKUP_PASSPHRASE:?thiếu BACKUP_PASSPHRASE}"
cipher=(-aes-256-cbc -pbkdf2 -iter 600000 -md sha256 -pass env:BACKUP_PASSPHRASE)

# Danh sách người đã xóa dữ liệu (chỉ id và thời điểm tạo), để xóa lại sau khi khôi phục.
# Chỉ thêm, không bớt: ngay sau khi khôi phục, cơ sở dữ liệu cũ chưa biết các lần xóa gần đây.
save_erased() {
  local list="$dir/da-xoa.csv" new="$dir/.da-xoa.new"
  touch "$list"
  psql -XAtq -v ON_ERROR_STOP=1 -c \
    "select id || ',' || floor(extract(epoch from created_at))::bigint from contacts where erased_at is not null" > "$new"
  sort -u "$list" "$new" > "$new.all"
  mv "$new.all" "$list"
  rm -f "$new"
}

backup() {
  local file="$dir/hi1-$1.dump.enc"
  pg_dump -Fc | openssl enc "${cipher[@]}" -salt > "$file.tmp"
  # Đọc lại được mới tính là xong.
  openssl enc -d "${cipher[@]}" -in "$file.tmp" | pg_restore --list > /dev/null
  mv "$file.tmp" "$file"
  psql -Xq -v ON_ERROR_STOP=1 -c "insert into settings (key, value)
    values ('backup', json_build_object('at', extract(epoch from now())))
    on conflict (key) do update set value = excluded.value" > /dev/null
  find "$dir" -name 'hi1-*.dump.enc' -mtime "+$keep_days" -delete
  echo "Đã sao lưu $file"
}

case "${1:-loop}" in
  now) save_erased; backup "$(date -u +%F-%H%M%S)" ;;
  restore)
    openssl enc -d "${cipher[@]}" -in "$2" | pg_restore --no-owner --exit-on-error --single-transaction -d "$PGDATABASE"
    echo "Đã khôi phục. Chạy tiếp: python -m app.cli erase-again <thư mục sao lưu>/da-xoa.csv" ;;
  loop)
    # Giờ Việt Nam là UTC+7. Lần đầu chạy thì sao lưu ngay, sau đó mỗi ngày một bản, từ 2 giờ sáng.
    while true; do
      day=$(TZ=ICT-7 date +%F); hour=$(TZ=ICT-7 date +%-H)
      (save_erased) || echo "Chưa ghi được danh sách đã xóa" >&2
      if [ ! -e "$dir/hi1-$day.dump.enc" ] && { [ "$hour" -ge 2 ] || ! ls "$dir"/hi1-*.dump.enc > /dev/null 2>&1; }; then
        (backup "$day") || echo "Sao lưu hỏng, một giờ sau thử lại" >&2
      fi
      sleep 3600
    done ;;
  *) echo "Dùng: backup.sh [now | restore <tệp>]" >&2; exit 2 ;;
esac
