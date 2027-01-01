"""Evaluate accepted samples under their source lock. Check missing samples independently."""
import asyncio
import logging
from contextlib import asynccontextmanager

from app.db.connection import connect


def current_rules(db):
    return db.execute("""
        SELECT r.*,a.username AS editor FROM alert_rules r LEFT JOIN accounts a ON a.id=r.changed_by
        ORDER BY version DESC LIMIT 1
    """).fetchone()


def event(db, alert_id, action, note="", actor=None):
    db.execute("INSERT INTO alert_events(alert_id,action,note,actor_id) VALUES (%s,%s,%s,%s)",
               (alert_id, action, note, actor))


def retire(db, asset_id, reason, actor=None):
    rows = db.execute("""
        UPDATE alerts SET closed_at=now(),version=version+1
        WHERE asset_id=%s AND closed_at IS NULL AND recovered_at IS NULL RETURNING id
    """, (asset_id,)).fetchall()
    for row in rows:
        event(db, row["id"], "停止监控", reason, actor)


def consecutive(rows, metric, rules):
    # Newest first. A long reporting gap interrupts the run.
    if len(rows) < rules["consecutive"]:
        return False
    for index, row in enumerate(rows[:rules["consecutive"]]):
        if row[metric] < rules[metric]:
            return False
        if index and (rows[index-1]["sampled_at"] - row["sampled_at"]).total_seconds() > 35:
            return False
    return True


def recover(db, alert_id, note):
    db.execute("UPDATE alerts SET recovered_at=now(),version=version+1 WHERE id=%s", (alert_id,))
    event(db, alert_id, "自动恢复", note)


def evaluate(db, asset_id):
    rules = current_rules(db)
    rows = db.execute("""
        SELECT m.sampled_at,m.cpu,
            100.0*(m.memory_total::numeric-m.memory_available)/m.memory_total AS memory,
            100.0*(m.disk_total::numeric-m.disk_free)/m.disk_total AS disk
        FROM host_metrics m JOIN metric_sources s ON s.asset_id=m.asset_id
        JOIN assets a ON a.id=m.asset_id
        WHERE m.asset_id=%s AND m.sampled_at >= greatest(s.enrolled_at,a.updated_at,%s)
        ORDER BY m.sampled_at DESC LIMIT %s
    """, (asset_id, rules["changed_at"], rules["consecutive"])).fetchall()
    opened = db.execute("""
        SELECT id,metric FROM alerts WHERE asset_id=%s AND recovered_at IS NULL
        AND closed_at IS NULL FOR UPDATE
    """, (asset_id,)).fetchall()
    active = {r["metric"]: r["id"] for r in opened}
    if "timeout" in active:
        recover(db, active["timeout"], "已重新收到主机指标")
    if not rows:
        return
    for metric in ("cpu", "memory", "disk"):
        value = rows[0][metric]
        threshold = rules[metric]
        if metric in active:
            if value < threshold:
                recover(db, active[metric], f"当前值 {value:.2f}%，低于生效阈值 {threshold}%")
            else:
                db.execute("UPDATE alerts SET last_hit=now(),hits=hits+1,observed=%s WHERE id=%s",
                           (value, active[metric]))
        elif consecutive(rows, metric, rules):
            alert = db.execute("""
                INSERT INTO alerts(asset_id,name,ip,environment,metric,rule_version,threshold,observed,hits)
                SELECT id,name,ip,environment,%s,%s,%s,%s,%s FROM assets WHERE id=%s
                RETURNING id
            """, (metric, rules["version"], threshold, value, rules["consecutive"], asset_id)).fetchone()
            event(db, alert["id"], "触发告警", f"连续 {rules['consecutive']} 次达到 {threshold}%，触发值 {value:.2f}%")


def scan_timeouts():
    # A collector that never reported is measured from enrollment. Competing API
    # workers skip locked sources and the unique index protects repeated scans.
    with connect() as db:
        rules = current_rules(db)
        db.execute("""
            WITH expired AS (
                SELECT a.id,a.name,a.ip,a.environment,
                       floor(extract(epoch FROM now()-coalesce(s.last_seen,s.enrolled_at))) AS age
                FROM metric_sources s JOIN assets a ON a.id=s.asset_id
                WHERE a.lifecycle='使用中'
                  AND coalesce(s.last_seen,s.enrolled_at) <= now() - %s * interval '1 second'
                  AND NOT EXISTS (SELECT 1 FROM alerts t WHERE t.asset_id=a.id AND t.metric='timeout'
                                  AND t.closed_at IS NULL AND t.recovered_at IS NULL)
                FOR SHARE OF a SKIP LOCKED FOR UPDATE OF s SKIP LOCKED
            ), created AS (
                INSERT INTO alerts(asset_id,name,ip,environment,metric,rule_version,threshold,observed,hits)
                SELECT id,name,ip,environment,'timeout',%s,%s,age,1 FROM expired
                ON CONFLICT DO NOTHING RETURNING id,observed
            )
            INSERT INTO alert_events(alert_id,action,note)
            SELECT id,'触发告警','已连续 ' || observed || ' 秒未收到主机指标' FROM created
        """, (rules["timeout"], rules["version"], rules["timeout"]))


@asynccontextmanager
async def lifespan(app):
    stop = asyncio.Event()

    async def watch():
        while not stop.is_set():
            try:
                await asyncio.to_thread(scan_timeouts)
            except Exception:
                logging.exception("主机断采检查失败，将在下一轮重试")
            try:
                await asyncio.wait_for(stop.wait(), 10)
            except TimeoutError:
                pass

    task = asyncio.create_task(watch())
    try:
        yield
    finally:
        stop.set()
        await task
