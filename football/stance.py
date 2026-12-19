"""Our own judgment rules. External prices and models are evidence, not the verdict."""

from __future__ import annotations

from typing import Any

STANCE = (
    "以我们自己的判断为主。"
    "近况和积分是主证据，公开价格只用来对照，不直接当成结论。"
    "缺数据就写未知，不借用别人的模型补故事。"
    "赛前判断先锁定，赛后再对答案，用准确率决定下一次改哪一条规则。"
)


def our_lean(home_form: dict[str, Any], away_form: dict[str, Any]) -> dict[str, str]:
    if home_form.get("ppg") is None or away_form.get("ppg") is None:
        return {
            "lean": "观望",
            "reason": "近况样本不足，我们不借用市场价格代替自己的判断。",
        }
    home_gd = (home_form["gf"] - home_form["ga"]) / home_form["played"]
    away_gd = (away_form["gf"] - away_form["ga"]) / away_form["played"]
    home_strength = home_form["ppg"] + 0.15 * home_gd + 0.25
    away_strength = away_form["ppg"] + 0.15 * away_gd
    gap = home_strength - away_strength
    if abs(gap) < 0.35:
        return {
            "lean": "胶着",
            "reason": (
                f"主队强度 {home_strength:.2f}，客队强度 {away_strength:.2f}，差距不够，"
                "我们不给单边结论。"
            ),
        }
    if gap > 0:
        return {
            "lean": "主队方向",
            "reason": f"主队强度 {home_strength:.2f} 高于客队 {away_strength:.2f}，含主场修正。",
        }
    return {
        "lean": "客队方向",
        "reason": f"客队强度 {away_strength:.2f} 高于主队 {home_strength:.2f}。",
    }


def market_lean(probs: dict[str, float] | None) -> str:
    if not probs:
        return "价格未知"
    side = max(probs, key=probs.get)
    return {"home": "主队方向", "draw": "平局方向", "away": "客队方向"}[side]
