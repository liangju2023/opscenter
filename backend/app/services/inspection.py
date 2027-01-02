"""Read-only summaries based on recorded samples and versioned alert rules."""
from datetime import timedelta
from math import floor

from fastapi import HTTPException

from app.services.alerts import current_rules

METRICS = {"cpu": "CPU 使用率", "memory": "内存使用率", "disk": "磁盘占用率"}
CHECKS = {
    "cpu": "按 CPU 占用查看进程，核对同一时段的定时任务和请求量。",
    "memory": "查看内存占用最高的进程和交换空间，核对进程内存是否持续增长。",
    "disk": "核对根分区剩余空间、增长最快的目录和日志轮转记录。",
    "timeout": "核对采集器进程、最近上报日志和主机到平台的网络连通性。",
}
GAP_SECONDS = 35


def samples(db, asset_id, start, end):
    return db.execute("""
        SELECT m.sampled_at,m.cpu,
            (100.0*(m.memory_total-m.memory_available)/m.memory_total)::double precision AS memory,
            (100.0*(m.disk_total-m.disk_free)/m.disk_total)::double precision AS disk
        FROM host_metrics m JOIN metric_sources s ON s.asset_id=m.asset_id
        WHERE m.asset_id=%s AND m.sampled_at BETWEEN greatest(s.enrolled_at,%s) AND %s
        ORDER BY m.sampled_at
    """, (asset_id, start, end)).fetchall()


def summarize(rows, limits):
    if not rows:
        return []
    result = []
    for metric in METRICS:
        values = [row[metric] for row in rows]
        limit = limits[metric]
        peak = max(values)
        result.append(dict(metric=metric, threshold=limit, latest=round(values[-1], 2),
                           average=round(sum(values)/len(values), 2), peak=round(peak, 2),
                           peak_at=rows[values.index(peak)]["sampled_at"],
                           hits=sum(v >= limit for v in values)))
    return result


def inspect_host(db, asset_id):
    host = db.execute("""
        SELECT a.name,a.lifecycle,s.enrolled_at,s.last_seen,now() AS generated_at,
               (SELECT count(*) FROM alerts WHERE asset_id=a.id AND recovered_at IS NULL
                AND closed_at IS NULL) AS active
        FROM assets a LEFT JOIN metric_sources s ON s.asset_id=a.id WHERE a.id=%s
    """, (asset_id,)).fetchone()
    if not host:
        raise HTTPException(404, "未找到资产")
    rules = current_rules(db)
    end = host["generated_at"]
    start = end - timedelta(hours=1)
    rows = samples(db, asset_id, start, end) if host["enrolled_at"] else []
    metrics = summarize(rows, rules)
    times = [row["sampled_at"] for row in rows]
    if host["enrolled_at"]:
        times = [max(start, host["enrolled_at"]), *times, end]
    gaps = [(b-a).total_seconds() for a, b in zip(times, times[1:]) if (b-a).total_seconds() > GAP_SECONDS]
    checks = []
    if host["lifecycle"] != "使用中":
        checks.append("资产处于" + host["lifecycle"] + "状态，告警已暂停。请先核对资产状态。")
    if not host["enrolled_at"]:
        checks.append("主机尚未接入采集器，无法判断资源使用情况。")
    elif not rows or gaps:
        checks.append(CHECKS["timeout"])
    checks.extend(CHECKS[m["metric"]] for m in metrics if m["hits"])
    if host["active"]:
        checks.append("前往告警中心核查尚未恢复的告警和处理时间线。")
    if not rows or end - rows[-1]["sampled_at"] > timedelta(seconds=GAP_SECONDS):
        state = "数据不足" if not rows else "数据过期"
    elif len(rows) < rules["consecutive"]:
        state = "样本不足"
        checks.append("有效样本少于告警规则的连续次数，等待更多采样后再检查。")
    elif checks:
        state = "需要关注"
    else:
        state = "未发现异常"
    return {**host, "state": state, "count": len(rows), "first": rows[0]["sampled_at"] if rows else None,
            "gap_count": len(gaps), "longest_gap": floor(max(gaps, default=0)),
            "metrics": metrics, "checks": checks, "rule_version": rules["version"]}


def alert_facts(db, incident):
    """Use a historical window ending at the last hit. No asset text is included."""
    metric = incident["metric"]
    end = incident["last_hit"]
    rows = samples(db, incident["asset_id"], end-timedelta(minutes=15), end)
    changes = db.execute("""
        SELECT count(*) AS n FROM asset_events WHERE asset_id=%s
        AND created_at BETWEEN %s - interval '1 hour' AND %s
    """, (incident["asset_id"], incident["triggered_at"], incident["triggered_at"])).fetchone()["n"]
    state = {"pending": "待处理", "claimed": "处理中", "recovered": "已恢复", "closed": "已关闭"}
    if metric == "timeout":
        reading = f"触发时已有 {int(incident['observed'])} 秒没有上报，断采阈值为 {incident['threshold']} 秒。"
    else:
        reading = (f"{METRICS[metric]}最近异常值为 {incident['observed']:.2f}%，"
                   f"触发阈值为 {incident['threshold']}%，累计命中 {incident['hits']} 次。")
    facts = {"observation": reading, "status": "告警状态为" + state[incident["state"]] + "。",
             "changes": f"触发前 1 小时内有 {changes} 条资产变更记录。"}
    if rows:
        facts["window"] = f"最近异常时刻前 15 分钟内有 {len(rows)} 个可用样本。"
        for key, name in METRICS.items():
            values = [r[key] for r in rows]
            facts[key] = f"{name}均值 {sum(values)/len(values):.2f}%，峰值 {max(values):.2f}%。"
    else:
        facts["window"] = "没有保留该异常时段的样本，无法判断指标走势。"
    return facts
