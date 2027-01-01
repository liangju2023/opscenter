#!/bin/sh
# Local Docker Compose installation. The macOS job lasts only for this login session.
set -eu
cd "$(dirname "$0")/.."
umask 077
action=${1:-}
id=${2:-}
case "$id" in
    ''|0*|*[!0-9]*) echo '请提供有效的资产编号' >&2; exit 2 ;;
esac
label="local.opscenter.monitor.$id"
token="$PWD/secrets/collector-$id.token"
log="$PWD/logs/collector-$id.log"
python="$PWD/collector/.venv/bin/python"
case "$action" in
    status) launchctl list "$label" ;;
    stop) launchctl remove "$label" ;;
    revoke) docker compose exec -T api python -m app.collector revoke "$id" ;;
    bind)
        mkdir -p secrets
        if [ ! -e "$token" ]; then
            (set -C; openssl rand -hex 32 > "$token")
        fi
        docker compose exec -T api python -m app.collector bind "$id" < "$token"
        ;;
    start|run|once)
        test -x "$python" || { echo '请先创建采集器 Python 环境' >&2; exit 1; }
        test -s "$token" || { echo '请先执行 bind 绑定资产' >&2; exit 1; }
        device=${3:?请指定主网卡名称}
        "$python" -c 'import psutil,sys; sys.exit(0 if sys.argv[1] in psutil.net_io_counters(pernic=True) else "网卡不存在")' "$device"
        port=$(docker compose port web 80)
        case "$port" in
            127.0.0.1:*) port=${port##*:} ;;
            *) echo '只支持本机回环地址的 Web 服务' >&2; exit 1 ;;
        esac
        set -- "$python" "$PWD/collector/agent.py" "$id" "$device" --port "$port" --token-file "$token"
        case "$action" in
            start)
                mkdir -p logs
                if launchctl list "$label" >/dev/null 2>&1; then
                    echo '任务已存在，重新启动前请先执行 stop' >&2
                    exit 1
                fi
                launchctl submit -l "$label" -o "$log" -e "$log" -- "$@"
                ;;
            run) exec "$@" ;;
            once) exec "$@" --once ;;
        esac
        ;;
    *) echo '用法: sh scripts/monitor.sh bind|start|run|once|status|stop|revoke 资产编号 [网卡名]' >&2; exit 2 ;;
esac
