#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
umask 077
set -C
if [ ! -e .env ]; then
    password=$(openssl rand -hex 24)
    key=$(openssl rand -hex 32)
    sed -e "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$password/" \
        -e "s/^SSH_MASTER_KEY=.*/SSH_MASTER_KEY=$key/" .env.example > .env
    echo "已生成 .env，请单独备份并妥善保管。"
elif grep -Eq '^[[:space:]]*(export[[:space:]]+)?SSH_MASTER_KEY[[:space:]]*=' .env; then
    echo "已保留现有 .env。迁移时请确认已恢复原 SSH_MASTER_KEY。"
elif [ "${1:-}" = "--add-ssh-key" ]; then
    key=$(openssl rand -hex 32)
    printf '\nSSH_MASTER_KEY=%s\n' "$key" >> .env
    echo "已补充 SSH_MASTER_KEY，原配置保持不变。请单独备份 .env。"
else
    echo "已保留现有 .env。首次启用 SSH 可执行 sh scripts/init-env.sh --add-ssh-key，迁移时请恢复原密钥。"
fi
