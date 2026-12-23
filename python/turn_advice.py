"""Rule-based turn advice for the SkiIMU dashboard.  Pure: numpy + pandas only.

EXPERIMENTAL.  Every rule here comes from published coaching text and
manufacturer descriptions (docs/research/slalom_pro_turns.md and
docs/research/slalom_ski_models.md).  None of it has been checked against
on-water data or a coach.  Where absolute "pro" numbers are uncertain, the
rules compare each turn with the skier's OWN typical turn (median) instead.

Main entry points
-----------------
advise(turns, context) -> AdviceReport
report_to_frame(report) -> pandas.DataFrame   (one row per item, for a table)
top_items(report, n=3) -> list[AdviceItem]    (best few, for a summary card)

`turns`   one row per turn (see the column list in the module docs of
          motion3d.turn_phases); any column may be missing or NaN.
`context` dict: ski (key in SKI_PROFILES or None), speed_kmh, rope_m,
          mounting_calibrated (bool), is_synthetic (bool), on_water (bool),
          onside ("left" / "right" / None = the direction of the onside turns).

Levels: "good" (fine / informational), "try" (worth experimenting with),
"watch" (the biggest differences from your own pattern).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

LEVEL_RANK = {"good": 0, "try": 1, "watch": 2}

CAT_TIMING = "Turn start/timing"
CAT_ROT = "Rotation"
CAT_EDGE = "Edge/angle"
CAT_PITCH = "Pitch/balance"
CAT_CONS = "Consistency"
CAT_COURSE = "Course"
CAT_CONF = "Data confidence"
CAT_NOTE = "Measurement note"
CAT_SKI = "Ski focus"

# ---------------------------------------------------------------------------
# Tunable thresholds (placeholders until on-water data exist)
# ---------------------------------------------------------------------------
MIN_TURNS_RELATIVE = 4        # need this many valid values to compare with "your median"
MIN_PER_SIDE = 3              # need this many to use a per-side median
PRE_LONG, PRE_SHORT = 1.35, 0.65        # pre-turn duration vs median
KNEE_FRAC_DIFF = 0.10                    # knee position as share of cycle vs median
OVER_ROT_DUR = 0.85                      # "short" true turn vs median
LOW_ANGLE_TRY, LOW_ANGLE_WATCH = 0.80, 0.65
HIGH_ANGLE = 1.25
SLOW_RATE, SLOW_DUR = 0.75, 1.25
NOSE_UP_EXTRA_DEG, NOSE_UP_MIN_DEG = 6.0, 5.0
EDGE_LOW, EDGE_ABS_LOW_DEG = 0.80, 60.0
EDGE_SLOW_DROP = 0.15                    # mean/peak edge ratio below the median ratio by this
ASYM_TRY, ASYM_WATCH = 0.15, 0.25        # research 7.2: ">~15-20 %" placeholder
CV_TRY, CV_WATCH = 0.20, 0.30
TREND_PCT = 20.0
YAW_GAP_RATIO = 0.88
CYCLE_OFF_PCT = 25.0
LATE_DECEL_EXTRA_G, LATE_DECEL_MIN_G = 0.10, 0.10   # Vapor rule: slowing before the ball vs own median (placeholder)

# ---------------------------------------------------------------------------
# Ski profiles: the rules read this table; they do not hard-code ski text.
# basis labels: measured / coach opinion / manufacturer claim / hypothesis
# ---------------------------------------------------------------------------
_GENERIC_BASIS = "No ski chosen: generic advice from slalom_pro_turns.md (coach opinion + hypothesis)"

SKI_PROFILES: dict[str, dict] = {
    "simple": {
        "name": "Unknown ski (generic advice)",
        "tendency": "No ski-specific tendencies are applied.",
        "over_rot_factor": 1.30, "over_rot_level": "try",
        "over_rot_text": "Stay tall and let the ski finish the turn on its own instead of pushing the back foot round. Keep your weight forward and stacked over the ski.",
        "slow_round_level": "try",
        "slow_round_text": "The turn was slow and wide. Try rolling onto the new edge a little earlier and committing to the turn at the apex of your pre-turn.",
        "nose_up_level": "try",
        "nose_up_text": "The tip rose during the turn, which often means weight drifted back. Try moving forward and up over the front foot in the pre-turn.",
        "nose_up_offside_text": None,
        "low_angle_text": "Try reaching a little wider and sinking into the turn so the ski can come all the way round before you load the rope.",
        "edge_level": "try",
        "edge_text": "Try rolling the ski onto its edge a bit sooner after the edge change, and keep leaning against the handle through the wakes.",
        "asym_text": "Pick the weaker side and copy the feel of the stronger one: same timing of the edge change, same reach.",
        "pre_note": "",
        "focus": ["Pick your ski for ski-specific advice."],
        "basis": _GENERIC_BASIS,
    },
    "d3_neo3": {
        "name": "D3 NEO III",
        "tendency": "Quick, sharp rotation is normal on this ski. Watch over-rotation and a rising tip (rider behind).",
        "over_rot_factor": 1.40, "over_rot_level": "watch",
        "over_rot_text": "This ski turns very quickly, so over-turning is its usual failure. Stay forward and stacked, and do not add a push with the back foot. D3 says moving the fin back or adding depth can calm a ski that over-turns (one change at a time).",
        "slow_round_level": "try",
        "slow_round_text": "A slow, wide turn is unusual on this ski. Attack the entry: move forward earlier and trust the wider front of the ski to hold you.",
        "nose_up_level": "watch",
        "nose_up_text": "On this narrow-tailed ski a rising tip often means you are behind and the tail is sinking. Move forward over the front foot in the pre-turn and trust the forebody. If it shows up mostly on onside turns, D3's fin guide says to try the fin further back.",
        "nose_up_offside_text": None,
        "low_angle_text": "This ski rotates easily, so a short turn is more likely a late or passive entry than the ski. Move forward earlier and let it rotate.",
        "edge_level": "try",
        "edge_text": "D3 describes quick edge-to-edge response for this ski. A low or slow edge may mean a passive entry. Move forward and commit to the edge earlier. D3 fin guide: less depth or fin forward makes turns easier to start.",
        "asym_text": "D3 says this ski should turn the same on both sides, so look at your technique first. The weaker side may need more forward movement.",
        "pre_note": "A narrow tail rotates instantly, so a long pre-turn can leave you too little time to finish.",
        "focus": [
            "Sharp, quick rotation is normal on this ski. Watch for over-rotation.",
            "Nose-up during the turn often means you are behind on this narrow-tailed ski.",
            "Stay forward from the pre-turn to the apex.",
        ],
        "basis": "slalom_ski_models §7.1-7.2 NEO III: manufacturer claim (quickest turning, narrow tail) + hypothesis; fin tips from D3 fin guide",
    },
    "d3_ion4": {
        "name": "D3 ION 4",
        "tendency": "Rounder, more progressive turns are normal. Look for level pitch and left/right symmetry.",
        "over_rot_factor": 1.25, "over_rot_level": "try",
        "over_rot_text": "A sharp spike is not what this ski is built for. It may mean the back foot is forcing the rotation. Try carving the turn rather than pivoting it, and stay centred over both feet.",
        "slow_round_level": "good",
        "slow_round_text": "A rounder, slower turn is normal for this ski. Only act if the turn angle is also short or you lose a lot of speed: then try an earlier, progressive edge change.",
        "nose_up_level": "try",
        "nose_up_text": "This ski likes a centred stance. A rising tip may mean you sat back. Stay centred, let the wide tail carry the finish, and do not push the tail.",
        "nose_up_offside_text": None,
        "low_angle_text": "A round turn is fine, but the angle is short here. Try an earlier, progressive edge change and a little more patience before you load the rope.",
        "edge_level": "try",
        "edge_text": "This is a rhythm ski, so a moderate edge angle is fine. Check that the edge builds smoothly and does not get weaker later in the run.",
        "asym_text": "D3 describes this ski as very even on both sides. A gap here points to technique. D3 especially mentions building angle on the onside.",
        "pre_note": "",
        "focus": [
            "Round turns are normal on this ski. Do not chase sharp rotation.",
            "Keep the nose pitch level and the two sides alike.",
            "Aim to build the angle before you load the rope.",
        ],
        "basis": "slalom_ski_models §7.1-7.2 ION 4: manufacturer claim (balanced stance, symmetric turns) + hypothesis; ION 4 uses the ION III shape",
    },
    "radar_vapor_pro": {
        "name": "Radar Vapor Pro Build",
        "tendency": "Rolls onto edge early and fast, carries speed. Watch speed control before the ball, and a rising tip (stall), especially on the offside.",
        "over_rot_factor": 1.30, "over_rot_level": "try",
        "over_rot_text": "Radar riders say this ski comes round without over-turning, so a spike like this is unexpected. Check whether the back foot is pivoting the ski, and check the fin and binding settings.",
        "slow_round_level": "try",
        "slow_round_text": "On this ski a slow turn usually means a late or tentative roll. Roll earlier and decisively off the second wake. The ski sets angle early if you let it.",
        "nose_up_level": "try",
        "nose_up_text": "This ski is built for tip-down drive. A rising tip means you are fighting that. Drive your hips forward through the load. Check the bindings are at the Radar setting and not further back.",
        "nose_up_offside_text": "On the offside this ski can stall if you sit back. Drive forward and arc in early on the offside turn.",
        "low_angle_text": "This ski sets angle early if you roll early. Try rolling earlier and decisively off the second wake.",
        "edge_level": "watch",
        "edge_text": "This ski should roll early and onto a high edge. A low or slow edge means you may not be moving across and forward. Roll early and decisively off the second wake.",
        "asym_text": "Older Vapors were weaker on the offside. If the offside is the weaker side, drive forward and arc in early on that side.",
        "pre_note": "This ski carries speed with little input, so use the pre-turn to bleed speed before the ball.",
        "late_decel_text": "This ski carries speed, so slow down early and smoothly in the pre-turn rather than braking hard just before the ball. Let the ski arc out wide and use the width to control speed.",
        "focus": [
            "Early, fast roll onto the edge is normal on this ski.",
            "Control speed before the ball: the ski carries speed, so a late hard slow-down is a risk.",
            "A rising tip (stall) is most likely on the offside.",
        ],
        "basis": "slalom_ski_models §7.1-7.2 Vapor Pro 2027: manufacturer claim (rolls early, tip-down drive) + rider opinion (older models) + hypothesis",
    },
}


# ---------------------------------------------------------------------------
# Result types
# ---------------------------------------------------------------------------
@dataclass
class AdviceItem:
    turn_index: int | None      # row position in the turns table; None = whole run
    buoy: str                   # "", "Gate", "1".."6", "Exit"
    category: str
    level: str                  # good / try / watch
    observation: str
    why: str
    suggestion: str
    basis: str
    rule: str = ""              # short rule id, used to avoid repeats in top_items
    deviation: float = 0.0      # size of the difference, used only for ranking


@dataclass
class AdviceReport:
    items: list[AdviceItem] = field(default_factory=list)
    caveats: list[str] = field(default_factory=list)
    ski_key: str = "simple"
    ski_name: str = ""
    n_turns: int = 0


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def _f(v) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return float("nan")
    return x if math.isfinite(x) else float("nan")


def _ok(*vals) -> bool:
    return all(not math.isnan(v) for v in vals)


def _ski_key(ctx: dict) -> str:
    k = ctx.get("ski")
    return k if k in SKI_PROFILES else "simple"


def _col(df: pd.DataFrame, name: str) -> np.ndarray:
    if name in df.columns:
        return pd.to_numeric(df[name], errors="coerce").to_numpy(dtype=float)
    return np.full(len(df), np.nan)


def _pct(x: float, ref: float) -> float:
    return (x - ref) / ref * 100.0 if ref else float("nan")


def _more_less(x: float, ref: float, what: str = "your typical turn") -> str:
    p = _pct(x, ref)
    if not _ok(p):
        return ""
    if abs(p) < 1:
        return f"about the same as {what}"
    return f"{abs(p):.0f} % {'more' if p > 0 else 'less'} than {what}"


class _Ref:
    """Median of a column for the whole run and for each turn direction."""

    def __init__(self, df: pd.DataFrame, name: str):
        self.v = _col(df, name)
        self.dirs = (df["direction"].astype(str).str.lower().to_numpy()
                     if "direction" in df.columns else np.array([""] * len(df)))
        self.all = self._med(np.isfinite(self.v))

    def _med(self, mask) -> float:
        vals = self.v[mask]
        vals = vals[np.isfinite(vals)]
        return float(np.median(vals)) if len(vals) >= MIN_TURNS_RELATIVE else float("nan")

    def side_n(self, d: str) -> int:
        return int(np.sum((self.dirs == d) & np.isfinite(self.v)))

    def for_side(self, d: str) -> float:
        """Own-side median if enough turns on that side, else the whole-run median."""
        if d in ("left", "right") and self.side_n(d) >= MIN_PER_SIDE:
            vals = self.v[(self.dirs == d) & np.isfinite(self.v)]
            return float(np.median(vals))
        return self.all


def _clip_level(level: str, low_conf: bool) -> str:
    return "try" if (low_conf and level == "watch") else level


def _buoy_num(label) -> int | None:
    s = str(label).strip()
    return int(s) if s.isdigit() and 1 <= int(s) <= 6 else None


def _is_offside(direction: str, onside) -> bool | None:
    if onside in ("left", "right") and direction in ("left", "right"):
        return direction != onside
    return None


# ---------------------------------------------------------------------------
# Main entry
# ---------------------------------------------------------------------------
def advise(turns, context: dict | None = None) -> AdviceReport:
    ctx = dict(context or {})
    key = _ski_key(ctx)
    prof = SKI_PROFILES[key]
    df = turns.reset_index(drop=True) if isinstance(turns, pd.DataFrame) else pd.DataFrame()
    rep = AdviceReport(ski_key=key, ski_name=prof["name"], n_turns=len(df))
    calibrated = bool(ctx.get("mounting_calibrated"))
    on_water = bool(ctx.get("on_water"))
    onside = ctx.get("onside")

    # ---- caveats (always honest) ----
    rep.caveats.append(
        "Experimental: rule-based from published coaching and manufacturer descriptions, "
        "not yet checked against on-water data or a coach.")
    if ctx.get("is_synthetic"):
        rep.caveats.append("SYNTHETIC data: advice is a demonstration only.")
    if not on_water:
        rep.caveats.append("Bench recording: buoy advice is not meaningful.")
    if not calibrated:
        rep.caveats.append(
            "Edge and pitch advice was skipped because the mounting is not calibrated. "
            "To calibrate: hold the ski flat for a few seconds, then tilt it onto one edge "
            "for about 15 seconds, then use the Calibrate page.")
    if key == "simple":
        rep.caveats.append("Pick your ski for ski-specific advice. Advice below is generic.")
    if len(df) == 0:
        rep.caveats.append("No turns were found, so there is no advice.")
        return rep
    if len(df) < MIN_TURNS_RELATIVE:
        rep.caveats.append(
            f"Only {len(df)} turns: too few to compare with your own typical turn, so most rules are skipped.")

    # Edge angles arrive signed (+ = right edge down, so left turns are negative). Every rule compares
    # edge SIZE with the skier's own typical size, so use magnitudes; the turn direction says which edge.
    edge_cols = [c for c in ("peak_edge_deg", "mean_edge_deg") if c in df.columns]
    if edge_cols:
        df = df.copy()
        for c in edge_cols:
            df[c] = np.abs(_col(df, c))

    refs = {n: _Ref(df, n) for n in (
        "turn_angle_abs_deg", "turn_duration_s", "pre_turn_duration_s", "peak_heading_rate_dps",
        "peak_nose_pitch_deg", "peak_edge_deg", "mean_edge_deg", "yaw_only_angle_deg", "width_at_buoy_m",
        "pre_turn_decel_g")}
    # fall back to |turn_angle_deg| when the absolute column is missing
    if np.all(np.isnan(refs["turn_angle_abs_deg"].v)) and "turn_angle_deg" in df.columns:
        df = df.copy()
        df["turn_angle_abs_deg"] = _col(df, "turn_angle_deg").__abs__()
        refs["turn_angle_abs_deg"] = _Ref(df, "turn_angle_abs_deg")

    n_fallback = 0
    for i in range(len(df)):
        row = df.iloc[i]
        d = str(row.get("direction", "")).lower()
        buoy = str(row.get("buoy", "") or "") if "buoy" in df.columns else ""
        buoy = "" if buoy.lower() in ("nan", "none") else buoy
        low_conf = (str(row.get("start_method", "")) == "rise_frac"
                    or str(row.get("window_source", "")).startswith("lobe"))   # "lobe" or "lobe_open"
        n_fallback += int(low_conf)

        def add(cat, level, obs, why, sug, basis, rule, dev=0.0):
            level = _clip_level(level, low_conf)
            if low_conf:
                obs += " (lower confidence: the turn shape was unclear)"
            rep.items.append(AdviceItem(i, buoy, cat, level, obs, why, sug, basis, rule,
                                        abs(dev) if _ok(dev) else 0.0))

        if low_conf:
            what = ("the turn start was found with the fallback rule" if str(row.get("start_method", "")) == "rise_frac"
                    else "the turn window came from the rotation lobe, not the edge")
            rep.items.append(AdviceItem(
                i, buoy, CAT_CONF, "try",
                f"For this turn, {what}.",
                "The numbers for this turn are less reliable because the turn shape was unclear.",
                "Check this turn on the 3D motion page before you act on its numbers.",
                "Project detection logic (not a research claim): confidence is lower; label: hypothesis",
                "fallback", 0.3))

        dur = _f(row.get("turn_duration_s"))
        pre = _f(row.get("pre_turn_duration_s"))
        ang = _f(row.get("turn_angle_abs_deg"))
        rate = _f(row.get("peak_heading_rate_dps"))
        ref_dur = refs["turn_duration_s"].for_side(d)
        ref_pre = refs["pre_turn_duration_s"].for_side(d)
        ref_ang = refs["turn_angle_abs_deg"].for_side(d)
        ref_rate = refs["peak_heading_rate_dps"].for_side(d)

        # --- Rule 1: pre-turn long / short vs true turn ---
        pre_fired = False
        if not low_conf and _ok(pre, ref_pre):
            r = pre / ref_pre if ref_pre else float("nan")
            squeezed = _ok(dur, ref_dur) and dur < OVER_ROT_DUR * ref_dur
            if _ok(r) and r >= PRE_LONG:
                pre_fired = True
                add(CAT_TIMING, "try" if squeezed else "good",
                    f"Pre-turn {pre:.2f} s, {_more_less(pre, ref_pre)}"
                    + (f"; the true turn was then short ({dur:.2f} s)." if squeezed else "."),
                    "The pre-turn is the outward glide before you sink into the turn. A long one is not wrong by itself (pros use it to slow down), but it can squeeze the true turn.",
                    ("Try starting to sink and reach a little sooner, so the true turn has room to finish. " if squeezed
                     else "If the turn still finishes well, this is fine. ") + prof["pre_note"],
                    "slalom_pro_turns §2.2, §4.2: coach opinion (long pre-turn) + hypothesis (timing numbers are inferred)",
                    "pre_long", abs(_pct(pre, ref_pre)) / 100)
            elif _ok(r) and r <= PRE_SHORT:
                pre_fired = True
                add(CAT_TIMING, "try",
                    f"Pre-turn {pre:.2f} s, {_more_less(pre, ref_pre)}.",
                    "A short pre-turn can mean you turned in before the ski had used up its outward swing, which often costs width.",
                    "Try riding the ski out a little wider and wait for the apex of the pre-turn before you sink into the turn. " + prof["pre_note"],
                    "slalom_pro_turns §2.1, §7 (Rossi: turn at the apex of the pre-turn): coach opinion",
                    "pre_short", abs(_pct(pre, ref_pre)) / 100)

        # --- Rule 2: knee late/early within the cycle ---
        if not low_conf and not pre_fired:
            frac = _knee_frac(row)
            ref_frac = _median_knee_frac(df, d)
            if _ok(frac, ref_frac) and abs(frac - ref_frac) >= KNEE_FRAC_DIFF:
                late = frac > ref_frac
                add(CAT_TIMING, "try",
                    f"The turn started {frac * 100:.0f} % of the way through the cycle, "
                    f"{'later' if late else 'earlier'} than your usual {ref_frac * 100:.0f} %.",
                    "When the true turn starts changes how much room you have to finish it before the next edge change.",
                    ("Try sinking into the turn a little sooner. " if late
                     else "Try waiting a little longer at the apex of the pre-turn. ") + prof["pre_note"],
                    "slalom_pro_turns §7: hypothesis (knee threshold and timing are inferred, not measured)",
                    "knee_late" if late else "knee_early", abs(frac - ref_frac) * 4)

        # --- Rule 3: over-rotation ---
        over = False
        if _ok(rate, ref_rate) and ref_rate > 0:
            fast = rate > prof["over_rot_factor"] * ref_rate
            short = (not _ok(dur, ref_dur)) or dur < OVER_ROT_DUR * ref_dur
            if fast and short and (_ok(dur, ref_dur) or rate > (prof["over_rot_factor"] + 0.2) * ref_rate):
                over = True
                txt = f"Peak turn rate {rate:.0f} °/s, {_more_less(rate, ref_rate)}"
                if _ok(dur, ref_dur):
                    txt += f", in a short turn ({dur:.2f} s, {_more_less(dur, ref_dur)})"
                add(CAT_ROT, prof["over_rot_level"], txt + ".",
                    "A very sharp, short rotation can overshoot the angle you want and cost speed, so it may be over-rotation.",
                    prof["over_rot_text"],
                    prof["basis"] + " | slalom_pro_turns §6.4 (overshoot): hypothesis",
                    "over_rot", abs(_pct(rate, ref_rate)) / 100)

        # --- Rule 4: low / high turn angle, slow wide turn ---
        if _ok(ang, ref_ang) and ref_ang > 0:
            r = ang / ref_ang
            if r < LOW_ANGLE_TRY:
                add(CAT_ROT, "watch" if r < LOW_ANGLE_WATCH else "try",
                    f"Turn angle {ang:.0f}°, {_more_less(ang, ref_ang)}.",
                    "A turn that does not come all the way round may mean the ski was not finished before you loaded the rope.",
                    prof["low_angle_text"],
                    prof["basis"] + " | slalom_pro_turns §6.2: hypothesis (pros about 55-80° true-turn angle, inferred)",
                    "low_angle", abs(1 - r))
            elif r >= HIGH_ANGLE and not over:
                add(CAT_ROT, "good",
                    f"Turn angle {ang:.0f}°, {_more_less(ang, ref_ang)}.",
                    "A bigger angle usually means more width and swing. Coaches note pros do not have the smallest turns.",
                    "If it came with good speed out of the turn, keep doing it. If the next turn felt rushed, aim for your usual angle.",
                    "slalom_pro_turns §4.4 (Vaughn): coach opinion",
                    "high_angle", abs(r - 1) * 0.5)
            if (_ok(rate, ref_rate, dur, ref_dur) and rate < SLOW_RATE * ref_rate
                    and dur > SLOW_DUR * ref_dur and not over):
                add(CAT_ROT, prof["slow_round_level"],
                    f"Peak turn rate {rate:.0f} °/s ({_more_less(rate, ref_rate)}) over a long turn ({dur:.2f} s).",
                    "A slow, wide turn takes time you need for the next edge change.",
                    prof["slow_round_text"],
                    prof["basis"] + " | slalom_ski_models §7.2 (long turn, low peak rate): hypothesis",
                    "slow_round", abs(_pct(rate, ref_rate)) / 100)

        # --- Rules 5-6 need a mounting calibration ---
        if calibrated:
            # Vapor rule: slowing down late, just before the turn starts (pre_turn_decel_g, + = slowing)
            dec = _f(row.get("pre_turn_decel_g"))
            ref_dec = refs["pre_turn_decel_g"].for_side(d)
            if (rep.ski_key == "radar_vapor_pro" and _ok(dec, ref_dec) and dec > ref_dec + LATE_DECEL_EXTRA_G
                    and dec > LATE_DECEL_MIN_G):
                add(CAT_TIMING, "try",
                    f"Slowing down late before the ball: {dec:.2f} g of braking in the last 0.3 s before the turn, "
                    f"{dec - ref_dec:.2f} g more than your typical {ref_dec:.2f} g.",
                    "The Vapor carries speed, so a hard slow-down right at the ball can unsettle the turn.",
                    prof["late_decel_text"],
                    prof["basis"] + " | acceleration along the travel direction is an estimate; compared with your own median: hypothesis",
                    "late_decel", (dec - ref_dec) * 3)
            pitch = _f(row.get("peak_nose_pitch_deg"))
            ref_p = refs["peak_nose_pitch_deg"].for_side(d)
            if _ok(pitch, ref_p) and pitch > ref_p + NOSE_UP_EXTRA_DEG and pitch > NOSE_UP_MIN_DEG:
                off = _is_offside(d, onside)
                use_off = prof.get("nose_up_offside_text") and off is True
                level = "watch" if use_off else prof["nose_up_level"]
                add(CAT_PITCH, level,
                    f"Nose pitch +{pitch:.0f}° (nose up) in the true turn, "
                    f"{pitch - ref_p:.0f}° above your typical {ref_p:.0f}°.",
                    "A tip that rises in the turn often means weight has drifted toward the back foot.",
                    (prof["nose_up_offside_text"] + " " if use_off else "") + prof["nose_up_text"],
                    prof["basis"] + " | slalom_ski_models §7.2 (nose-up): manufacturer claim + hypothesis",
                    "nose_up", (pitch - ref_p) / 10)

            pk = _f(row.get("peak_edge_deg"))
            mn = _f(row.get("mean_edge_deg"))
            ref_pk = refs["peak_edge_deg"].for_side(d)
            low_edge = _ok(pk, ref_pk) and pk < EDGE_LOW * ref_pk and pk < EDGE_ABS_LOW_DEG
            ratio = mn / pk if _ok(pk, mn) and pk > 0 else float("nan")
            ratios = _col(df, "mean_edge_deg") / np.where(_col(df, "peak_edge_deg") > 0, _col(df, "peak_edge_deg"), np.nan)
            ratios = ratios[np.isfinite(ratios)]
            ref_ratio = float(np.median(ratios)) if len(ratios) >= MIN_TURNS_RELATIVE else float("nan")
            slow_edge = _ok(ratio, ref_ratio) and ratio < ref_ratio - EDGE_SLOW_DROP
            if low_edge:
                add(CAT_EDGE, prof["edge_level"],
                    f"Peak edge angle {pk:.0f}°, {_more_less(pk, ref_pk)}.",
                    "Edge angle is what lets the ski hold and carve; a low peak often means a flatter, skiddier turn.",
                    prof["edge_text"],
                    prof["basis"] + " | slalom_pro_turns §3: measured (advanced amateurs peak about 44-59°) for the range only",
                    "edge_low", abs(_pct(pk, ref_pk)) / 100)
            elif slow_edge:
                add(CAT_EDGE, prof["edge_level"],
                    f"The edge built slowly: average edge was {ratio * 100:.0f} % of the peak "
                    f"(your usual is {ref_ratio * 100:.0f} %).",
                    "A slow build means the ski spent less of the turn on a strong edge.",
                    prof["edge_text"],
                    prof["basis"] + " | slalom_pro_turns §3: coach opinion (roll to max at the wake) + hypothesis",
                    "edge_slow", (ref_ratio - ratio) * 2)

    _run_level(df, rep, refs, ctx, prof, calibrated, on_water, onside, n_fallback)
    return rep


# ---------------------------------------------------------------------------
# Whole-run rules
# ---------------------------------------------------------------------------
def _knee_frac(row) -> float:
    a, k, b = _f(row.get("t_cycle_start_s")), _f(row.get("t_turn_start_s")), _f(row.get("t_cycle_end_s"))
    if _ok(a, k, b) and b > a:
        return (k - a) / (b - a)
    return float("nan")


def _median_knee_frac(df: pd.DataFrame, d: str) -> float:
    fr = np.array([_knee_frac(df.iloc[j]) for j in range(len(df))])
    ok = np.isfinite(fr)
    if "direction" in df.columns:
        dirs = df["direction"].astype(str).str.lower().to_numpy()
        side = ok & (dirs == d)
        if side.sum() >= MIN_PER_SIDE:
            return float(np.median(fr[side]))
    return float(np.median(fr[ok])) if ok.sum() >= MIN_TURNS_RELATIVE else float("nan")


def _run_level(df, rep, refs, ctx, prof, calibrated, on_water, onside, n_fallback):
    def add(cat, level, obs, why, sug, basis, rule, dev=0.0, buoy=""):
        rep.items.append(AdviceItem(None, buoy, cat, level, obs, why, sug, basis, rule,
                                    abs(dev) if _ok(dev) else 0.0))

    dirs = (df["direction"].astype(str).str.lower().to_numpy()
            if "direction" in df.columns else np.array([""] * len(df)))

    # Ski focus (what to look for on this ski)
    if rep.ski_key != "simple":
        add(CAT_SKI, "good", f"Ski chosen: {prof['name']}.", prof["tendency"],
            " ".join(prof["focus"]), prof["basis"], "ski_focus")

    # Left vs right asymmetry (and onside vs offside)
    best = None
    for col, label, unit in (("turn_angle_abs_deg", "turn angle", "°"),
                             ("peak_heading_rate_dps", "peak turn rate", " °/s"),
                             ("turn_duration_s", "turn duration", " s")):
        v = refs[col].v
        lm, rm = v[(dirs == "left") & np.isfinite(v)], v[(dirs == "right") & np.isfinite(v)]
        if len(lm) >= MIN_PER_SIDE and len(rm) >= MIN_PER_SIDE:
            a, b = float(np.median(lm)), float(np.median(rm))
            if a > 0 and b > 0:
                gap = abs(a - b) / ((a + b) / 2)
                if best is None or gap > best[0]:
                    best = (gap, label, unit, a, b)
    if best and best[0] >= ASYM_TRY:
        gap, label, unit, a, b = best
        nm = {"left": "left", "right": "right"}
        if onside in ("left", "right"):
            off = "right" if onside == "left" else "left"
            nm = {onside: f"{onside} (onside)", off: f"{off} (offside)"}
        dec = 2 if unit == " s" else 0
        add(CAT_CONS, "watch" if gap >= ASYM_WATCH else "try",
            f"Typical {label} is {a:.{dec}f}{unit} on {nm['left']} turns and {b:.{dec}f}{unit} on {nm['right']} turns "
            f"({gap * 100:.0f} % apart).",
            "A big gap between the two sides usually means one side is easier for you, or the ski reacts differently on it.",
            prof["asym_text"],
            "slalom_ski_models §7.2 (asymmetry, >15-20 % is a placeholder threshold): hypothesis; "
            "Bray-Miners 2011 found dominant vs non-dominant differences: measured",
            "asym", gap * 3)

    # Turn-to-turn consistency per side
    v = refs["turn_angle_abs_deg"].v
    worst = None
    for side in ("left", "right"):
        x = v[(dirs == side) & np.isfinite(v)]
        if len(x) >= MIN_PER_SIDE and np.mean(x) > 0:
            cv = float(np.std(x, ddof=1) / np.mean(x))
            if worst is None or cv > worst[0]:
                worst = (cv, side, len(x))
    if worst and worst[0] >= CV_TRY:
        add(CAT_CONS, "watch" if worst[0] >= CV_WATCH else "try",
            f"Turn angle varies by {worst[0] * 100:.0f} % from turn to turn on {worst[1]} turns ({worst[2]} turns).",
            "Turns that vary a lot are harder to repeat, and make it hard to see what actually helps.",
            "Pick one cue (for example when you start to sink) and keep it the same for the whole pass.",
            "slalom_ski_models §7.1 (low turn-to-turn variation expected): hypothesis; threshold is a placeholder",
            "cv", worst[0] * 3)

    # Yaw-only vs true heading
    yo, ta = _col(df, "yaw_only_angle_deg"), _col(df, "turn_angle_abs_deg")
    m = np.isfinite(yo) & np.isfinite(ta) & (ta > 0)
    if m.sum() >= MIN_TURNS_RELATIVE:
        ratio = float(np.median(np.abs(yo[m]) / ta[m]))
        if ratio < YAW_GAP_RATIO:
            add(CAT_NOTE, "good",
                f"Note: the simple yaw reading shows {abs(1 - ratio) * 100:.0f} % less rotation than the true heading change (median of {int(m.sum())} turns).",
                "When the ski is on edge, the yaw gauge only sees part of the turn; the rest shows up on another axis.",
                "Nothing to change. Use the true heading angle for turn comparisons.",
                "slalom_pro_turns §6.3 (exact kinematics; 50° edge reads about 64 %): measured/maths, high confidence",
                "yaw_gap", 0.0)

    # Low-confidence share
    if len(df) and n_fallback / len(df) >= 0.4:
        rep.caveats.append(
            f"{n_fallback} of {len(df)} turns used fallback timing or rotation-lobe windows, so the turn shape was often unclear.")

    # Buoy-based rules need an on-water run
    if on_water:
        _buoy_rules(df, rep, ctx, calibrated, add)


def _buoy_rules(df, rep, ctx, calibrated, add):
    nums = np.array([(_buoy_num(b) or 0) for b in df["buoy"]]) if "buoy" in df.columns else np.zeros(len(df), int)

    def trend(col, label, unit, cat, rule, basis_text):
        v = _col(df, col)
        m = (nums > 0) & np.isfinite(v)
        if m.sum() < 5 or len(set(nums[m])) < 4:
            return
        # Compare SIZES: signed columns (edge: + right turns, - left turns) would average to about 0
        # and turn a small drift into thousands of percent.
        x, y = nums[m].astype(float), np.abs(v[m])
        med = float(np.median(y))
        if med < 1.0:
            return
        slope = np.polyfit(x, y, 1)[0]
        change = slope * (x.max() - x.min()) / med * 100
        if abs(change) >= TREND_PCT:
            down = change < 0
            add(cat, "try",
                f"{label.capitalize()} {'shrinks' if down else 'grows'} about {abs(change):.0f} % from buoy 1 to buoy 6 "
                f"(typical {med:.0f}{unit}).",
                "A steady drift across the pass can be fatigue, rope length, or speed building up; it is easier to fix once you see it.",
                ("Try keeping the same reach and sink on the late buoys as on the early ones." if down
                 else "Try to hold the same angle at every buoy; a growing angle can mean you are over-committing late in the pass."),
                basis_text, rule, abs(change) / 100)

    trend("turn_angle_abs_deg", "turn angle", "°", CAT_CONS, "trend_angle",
          "Own-run comparison, no published number: hypothesis")
    if calibrated:
        trend("peak_edge_deg", "peak edge angle", "°", CAT_EDGE, "trend_edge",
              "Own-run comparison, no published number: hypothesis")

    # Buoy clearance
    if "passed_outside" in df.columns:
        for i in range(len(df)):
            if str(df.iloc[i].get("passed_outside", "")).lower() == "no":
                b = str(df.iloc[i].get("buoy", "") or "")
                rep.items.append(AdviceItem(
                    i, b, CAT_COURSE, "watch",
                    "The ski seems to have passed inside this buoy.",
                    "Passing inside a buoy is a miss in the rules.",
                    "Check the course video; try to reach wider and start the turn earlier on this side.",
                    "slalom_pro_turns §1.1 (buoy rule): rule; the detection is a hypothesis",
                    "inside_buoy", 1.0))
    ref_w = _Ref(df, "width_at_buoy_m")
    if _ok(ref_w.all):
        for i in range(len(df)):
            w = _f(df.iloc[i].get("width_at_buoy_m"))
            if _ok(w) and w < 0.75 * ref_w.all:
                rep.items.append(AdviceItem(
                    i, str(df.iloc[i].get("buoy", "") or ""), CAT_COURSE, "try",
                    f"Width at the buoy {w:.1f} m, {_more_less(w, ref_w.all, 'your typical buoy')}.",
                    "Less width gives you less room to turn and often a rushed turn.",
                    "Try riding the pre-turn out wider before you sink into the turn.",
                    "slalom_pro_turns §4.2 (Nate Smith: early and wide): coach opinion",
                    "narrow", abs(_pct(w, ref_w.all)) / 100))

    # Cycle length versus buoy spacing
    sp = _f(ctx.get("speed_kmh"))
    cyc = _col(df, "t_cycle_end_s") - _col(df, "t_cycle_start_s")
    cyc = cyc[np.isfinite(cyc) & (cyc > 0)]
    if _ok(sp) and sp > 0 and len(cyc) >= MIN_TURNS_RELATIVE:
        expect = 41.0 / (sp / 3.6)
        med = float(np.median(cyc))
        diff = (med - expect) / expect * 100
        if abs(diff) >= CYCLE_OFF_PCT:
            add(CAT_TIMING, "try",
                f"A typical cycle lasts {med:.2f} s; at {sp:.0f} km/h one buoy interval is about {expect:.2f} s.",
                "Over a full pass the skier has to keep up with the boat, so a cycle far from this may be a partial or mis-split turn.",
                "Check that the turns found match the buoys you passed; speed may also be set wrongly.",
                "slalom_pro_turns §1.2 (41 m buoy spacing, rule + inference)",
                "cycle_len", abs(diff) / 100)


# ---------------------------------------------------------------------------
# Output helpers
# ---------------------------------------------------------------------------
_FRAME_COLS = ["turn", "buoy", "scope", "category", "level", "observation", "why", "suggestion", "basis", "rule"]


def report_to_frame(report: AdviceReport) -> pd.DataFrame:
    rows = [{
        "turn": (None if it.turn_index is None else it.turn_index + 1),
        "buoy": it.buoy,
        "scope": "run" if it.turn_index is None else "turn",
        "category": it.category,
        "level": it.level,
        "observation": it.observation,
        "why": it.why,
        "suggestion": it.suggestion,
        "basis": it.basis,
        "rule": it.rule,
    } for it in report.items]
    return pd.DataFrame(rows, columns=_FRAME_COLS)


def top_items(report: AdviceReport, n: int = 3) -> list[AdviceItem]:
    """The most useful few: watch > try > good, larger deviation first.
    Different rules are preferred over repeats of the same rule; 'ski focus'
    and measurement notes only fill leftover spots."""
    cand = [it for it in report.items if it.rule not in ("ski_focus", "yaw_gap")]
    cand.sort(key=lambda it: (-LEVEL_RANK.get(it.level, 0), -it.deviation))
    chosen, seen = [], set()
    for it in cand:
        if it.rule not in seen and len(chosen) < n:
            chosen.append(it)
            seen.add(it.rule)
    for it in cand:
        if len(chosen) >= n:
            break
        if it not in chosen:
            chosen.append(it)
    if len(chosen) < n:
        for it in report.items:
            if it not in chosen and len(chosen) < n:
                chosen.append(it)
    return chosen
