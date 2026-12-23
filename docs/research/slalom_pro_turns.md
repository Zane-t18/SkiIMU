# How professional slalom skiers turn, and what that means for an IMU turn metric

*Desk research, 22 December 2026. Nothing in this file was measured by this project. Labels used throughout:*
**[rule]** = official rulebook value · **[measured]** = published measurement (says who, what level of skier) ·
**[coaching]** = statement by a pro or coach (opinion, not measurement) · **[forum]** = forum post, second-hand ·
**[inference]** = my own calculation or reasoning from the sources (treat as a hypothesis to test).

**Limits of this research (read first).**
- I could not watch video frame by frame. Everything about Nate Smith and Freddie Winter comes from text: interviews, tip articles, race reports and forum comments.
- BallOfSpray (the main slalom technique forum) refused automated access (HTTP 403). Everything attributed to BallOfSpray below comes from **search-engine snippets only**, not from reading whole threads. Treat those items as leads.
- I found **no published measurement of the ski's heading (yaw) change, yaw rate, pitch or skid in slalom water skiing** at any level, and none for Nate Smith or Freddie Winter. The only ski-mounted IMU study I found (Bray-Miners 2011) is of advanced amateurs at 51.5 km/h on a long rope and reports roll only. The heading numbers in this file are therefore **inferences** from course geometry, published skier speeds and coaching statements.
- Rule numbers come from the IWWF Tournament Rules **2018** edition and the USA Water Ski (AWSA) Official Tournament Rules of **27 January 2024**, the newest full texts I could open. Course geometry has been stable for decades, but check the current IWWF rulebook before relying on tolerances.

---

## Summary

1. **The course sets the rhythm, not the rope.** The buoys are 41 m apart along the course and 11.5 m either side of the centre line. The boat runs at 58 km/h (men, 36.0 mph) or 55 km/h (women, 34.2 mph). So the skier has **2.55 s (men) / 2.68 s (women) per buoy**, whatever the rope length **[rule + inference]**. The full 259 m pass takes an ideal **16.08 s** at 58 km/h **[rule]**. From 38 off (11.25 m) and shorter, the rope is shorter than the 11.5 m buoy offset, so the skier has to reach and lean to get the ski round the buoy **[rule geometry]**.
2. **Phases.** Coaches describe the cycle as: the pull/load through the wakes, then the **edge change** near the centre line or second wake, then the **pre-turn** (an outbound arc on the new edge), then the **turn** around the buoy (reach, sink and "fall" into it, peak edge), then the **finish/connection**, then acceleration back into the next pull. The only on-water IMU study (advanced amateurs) put the five phases at about 0–30 % (approach), 30–60 % (apex), 60–85 % (exit), 85–95 % (wake crossing) and 95–100 % (next-turn initiation) of an edge-change-to-edge-change window **[measured]**. At 58 km/h that makes the pre-turn about 0.75 s and the true turn about 0.75 s **[inference]**.
3. **Where the edge change happens.** Advanced amateurs reach zero roll *after* the second wake **[measured]**. A 1996 review says the edge change begins "as soon as the skier has crossed the second wake" **[coaching/review]**. Nate Smith says the second wake is his target area **[coaching]**. Coach Gordon Rathbun says Nate "transitions early, dead center behind the boat" **[coaching, via forum quote]**. Every coach says the same thing: **"The edge change is not a change in direction"** (Corey Vaughn).
4. **Numbers I could find:**
   - Peak ski roll (edge): 44–59° per turn (advanced amateurs) **[measured]**.
   - Peak skier speed: 1.14–1.35 × boat speed (amateurs, measured) and about 1.37–1.58 × boat speed for pros (radar, second-hand). A free-ski maximum of 22.8 m/s (82 km/h) has been measured **[measured]**.
   - Rope load during cutting: 1.4–2.7 body weights (amateurs) **[measured]**, 4.1 body weights peak (free ski) **[measured]**, and more than 5 body weights simulated for ropes shorter than 10.75 m **[model]**.
   - Coaching target: finish the turn with **no more than about 45° of ski angle to the boat path** (Chris Rossi) **[coaching]**.
5. **Inferred heading change per turn for pros.** The rope keeps the skier's along-course speed equal to the boat's at the centre line. From that, the travel angle at the wakes is about arccos(boat speed ÷ skier speed), which gives **≈ 43–51°** for pros **[inference]**. The ski therefore swings from about +45° (pointing outward, at one edge change) to about −45° (at the next). That makes **≈ 85–110° of heading change between consecutive edge changes**, with a peak yaw rate of roughly **100–250 °/s** **[inference, unverified]**.
6. **Edge angle distorts yaw-only measurement badly.** On edge, the ski-frame yaw gyro sees only cos φ of the true heading rate: 64 % at 50° and 50 % at 60°. Most of the rest appears on the "pitch" gyro. The world-frame heading rate ψ̇ = (q sin φ + r cos φ)/cos θ fixes this. It is also forgiving: a 10° error in the roll estimate changes the heading rate by only about 1.5 % (the error grows with the cosine of the roll error, so small errors barely matter).
7. **Recommended definition (details in §6–§7).**
   - **Container window:** one turn = edge change to the next edge change, using roll-rate peaks or roll zero crossings with hysteresis. Its length in the course should be about one buoy interval (2.5–3.0 s).
   - **Headline number:** **Δψ_EC**, the world-frame heading change inside that window.
   - **The project owner's "true turn":** a sub-window from the heading-rate "knee" (the moment |ψ̇| first exceeds 35 % of that turn's peak) to the finish (|ψ̇| falls back below 35 %). Report Δψ_true and its share of Δψ_EC.
   - **Comparisons:** compare turns of the same skier at the same speed and rope first. Comparing across skiers or rope lengths needs skier speed (GPS), because heading change scales with arccos(V/v_peak).

---

## 1. Course geometry and timing

### 1.1 The official slalom course (IWWF Diagram 1 and AWSA Appendix, "Official Slalom Course")

Sources: IWWF Tournament Water Ski Rules 2018, Diagram 1 "Official Slalom course (2016)" and Rule 14 [S1]; AWSA Official Tournament Rules 2024, Rule 10.02 and Appendix "Official Slalom Course" [S2]. Both give the same dimension table.

| Dim. | Meaning (my reading of the table; the drawing itself did not survive text extraction) | Value | Tolerance (rule) | Allowed range |
|---|---|---|---|---|
| OA | Entrance gate to exit gate (overall) | **259 m** | ±¼ % | 258.353–259.648 m |
| A | Entrance gate to buoy 1 along the course (and, by symmetry, buoy 6 to exit gate) | **27 m** | ±½ % | 26.865–27.135 m |
| B | Buoy to buoy along the course | **41 m** | ±½ % | 40.795–41.205 m |
| C | Diagonal: gate centre to buoy 1, a survey check. √(27² + 11.5²) = 29.347 ✓ | 29.347 m | ±½ % | 29.200–29.494 m |
| D | Diagonal: buoy n to buoy n+1 across the course, a survey check. √(41² + 23²) = 47.011 ✓ | 47.011 m | ±½ % | 46.776–47.246 m |
| E | Entrance/exit **gate buoys**, offset from the centre line (gate 2.5 m wide) | **1.25 m** | ±5 % | 1.188–1.313 m |
| F | **Skier (turn) buoys**, offset from the centre line | **11.5 m** | ±1 % | 11.385–11.615 m; **the mean of the six F values must be ≥ 11.48 m** |
| G | **Boat guide buoys**, offset from the centre line (boat "tunnel") | **1.15 m** | ±10 % | 1.035–1.265 m |
| H | **Pre-gates** (boat-path alignment gates, green) before each entrance gate, at the 1.15 m guide width | **55 m** | ±½ % | 54.725–55.275 m |

Other course rules:
- The course has 6 skier buoys, 2 entrance gate buoys, 2 exit gate buoys and 12 boat guide buoys at the along-course position of each skier buoy. Pre-gates are optional in IWWF. AWSA requires them at record-capable events [S1, S2].
- The boat timing buoy at buoy 3 must be at 109/259 of the gate-to-gate distance, ±11.5 cm [S1]. This confirms buoy 3 is at 27 + 2·41 = 109 m.
- Boat path: the pylon must follow the centre line. In IWWF, a pylon deviation of more than **20 cm** from the centre leads to a reride decision [S1, Rule 14 end-course video]. AWSA Rule 10.07 refers to IWWF 8.15 for the boat-path tolerance [S2].
- Buoy rounding [rule]: "It is a miss to ride inside a buoy … or to ride over, straddle or jump over a buoy; but there is no penalty for grazing a buoy with a ski or part of the body." At the gates, the centre of the ski must pass inside the centre of the gate buoy (IWWF 14.06) [S1].

**Course coordinates for placing the skier.** x runs along the boat path from the entrance gate; y is lateral, + on the buoy 1 side.

| Element | x (m) | y (m) |
|---|---|---|
| Pre-gate (entry end) | −55 | ±1.15 |
| Entrance gate | 0 | ±1.25 |
| Buoy 1 / 2 / 3 / 4 / 5 / 6 | 27 / 68 / 109 / 150 / 191 / 232 | +11.5 / −11.5 / +11.5 / −11.5 / +11.5 / −11.5 |
| Boat guides | at each buoy's x | ±1.15 |
| Exit gate | 259 | ±1.25 |
| Pre-gate (far end) | 314 | ±1.15 |

The course is symmetric: buoy 6 to the exit gate is 27 m. On the return pass the buoys are renumbered, so "buoy 1" is on the same side relative to the direction of travel both ways. *Which* side (commonly the right) I did not verify from the drawing.

### 1.2 Boat speeds and speed tolerances

- **IWWF Rule 14.01** [S1]: men 58 km/h, women 55 km/h, rope shortened after the 6th pass (11.25 m). The first pass may start at lower speeds in 3 km/h steps. Men's finals start at 13.00 m, women's at 14.25 m.
- **AWSA Rule 10.06** [S2]: open men and Men 1–2 **58 km/h = 36.0 mph**; open women **55 km/h = 34.2 mph**. Lower steps: 52 = 32.3, 49 = 30.4, 46 = 28.6 mph. Masters men and women 55 km/h.

Boat times. IWWF 14.03 [S1], table "BOAT SPD"; times run from the entrance gate to the boat gate at each buoy. The AWSA "Record Tolerance" chart [S2] has the same values per buoy.

| Speed | Gate→1 (27 m) | Gate→2 | Gate→3 | Gate→4 | Gate→5 | Gate→6 | Full 259 m |
|---|---|---|---|---|---|---|---|
| 58 km/h fast / **ideal** / slow (s) | 1.64 / **1.68** / 1.71 | 4.15 / **4.22** / 4.28 | 6.67 / **6.77** / 6.84 | 9.20 / **9.31** / 9.41 | 11.73 / **11.86** / 11.97 | 14.25 / **14.40** / 14.53 | 16.00 / **16.08** / 16.16 |
| 55 km/h fast / **ideal** / slow (s) | 1.73 / **1.77** / 1.80 | 4.37 / **4.45** / 4.51 | 7.03 / **7.13** / 7.23 | 9.69 / **9.82** / 9.93 | 12.35 / **12.50** / 12.64 | 15.02 / **15.19** / 15.34 | 16.86 / **16.95** / 17.04 |

The AWSA 2024 record-tolerance chart prints the full-course window at 58 km/h as **15.92–16.22 s**, wider than IWWF 2018. I could not resolve the difference; use the rulebook in force. Most single-segment tolerances are about ±1–2 %.

**Time per buoy [inference from the rules]:**

| Boat speed | Buoy-to-buoy (41 m) | Gate→buoy 1 (27 m) |
|---|---|---|
| 58 km/h | 2.545 s | 1.68 s |
| 55 km/h | 2.684 s | 1.77 s |
| 52 km/h | 2.838 s | 1.87 s |
| 49 km/h | 3.012 s | 1.98 s |

The skier must keep up with the boat on average, so **one turn (buoy to buoy, or edge change to edge change) lasts one buoy interval at every rope length**. A shorter rope changes the *shape* of the cycle (higher on the boat, a faster swing, more reach), not its length. The Bray-Miners study measured a turn period of about 3 s at 51.5 km/h [S3], which matches 41 m ÷ 14.3 m/s = 2.87 s.

### 1.3 Rope lengths and the pylon

The rope is measured under 20 kg tension, **from the inside edge of the handle to the inside surface of the attaching loop**. The loop is "put directly over the pylon", so the official length is effectively handle to pylon, plus about 2.5 cm to the pylon centre, since the pylon post is 50.8 mm in diameter [IWWF 10.04, S1; AWSA note 4, S2]. The IWWF rope is a 16.75 m line plus a 1.5 m handle section = 18.25 m.

| Name | 15 off | 22 off | 28 off | 32 off | 35 off | 38 off | 39.5 off | 41 off | 43 off | 44 off | 45 off |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Length (m) | 18.25 | 16.00 | 14.25 | 13.00 | 12.00 | 11.25 | 10.75 | 10.25 | 9.75 | 9.50 | 9.25 (AWSA only) |
| Tolerance | ±15 cm | ±15 cm | ±15 cm | ±7.5 cm | ±7.5 cm | ±7.5 cm | ±7.5 cm | ±7.5 cm | ±7.5 cm | ±7.5 cm | ±7.5 cm |
| Colour (IWWF) | red | orange | yellow | green | blue | violet | white | pink | black | red | – |

Sources: IWWF 10.04 f) [S1] for lengths, tolerances and colours. The "off" names come from the AWSA matrix in 10.06 G and the rope chart [S2]. AWSA's long line is 23.00 m. "41.5 off" is **not** a standard line; the step after 41 off (10.25 m) is 43 off (9.75 m). The metric steps do not match the foot names exactly: 10.25 m is 33.6 ft, i.e. "41.4 off".

**Pylon [rule]** (IWWF 10.01 c [S1]; AWSA refers to its pylon diagram [S2]):
- on the boat centre line, about amidships;
- **0.65–1.20 m above the water** with the boat stationary and empty;
- must withstand 600 kg through 70° from the stern on both sides.

**Rope versus buoy offset [inference, simple geometry].** Rope angle here is measured from the course centre line, at the moment the handle is level with the buoy line:

| Line | 15 off | 22 off | 28 off | 32 off | 35 off | 38 off and shorter |
|---|---|---|---|---|---|---|
| Rope angle needed to put the *handle* on the buoy line | 39° | 46° | 54° | 62° | 73° | impossible: rope < 11.5 m |

At 43 off with the rope at 60–75°, the handle is 8.4–9.4 m out. The ski must get the remaining **2.1–3.1 m** from arm reach, body lean and the ski being outside the body. Leggett et al. (1996): "The rope length at this level of competition literally does not match the perpendicular distance between the tow boat and the buoy. Thus, skiers must use the length of their body to extend around the buoy" [S7].

### 1.4 Wakes

**Not found.** I found no published wake width or position for tournament boats at 34–36 mph. The AWSA Towboat Manual only requires that the wake "should not significantly affect the skier's performance" [S10].

Rough physics estimate **[inference, low confidence]**:
- The two wake crests leave the hull's sides (beam about 2.3 m) and spread at a half-angle α.
- For a fast planing boat (length Froude number ≈ 2), α is smaller than the classic 19.5° Kelvin angle (Rabaud & Moisy 2013 [S28]). Take 8–15° as a guess.
- With d = distance behind the transom, crest offset ≈ 1.15 m + d·tan α.
- At 43 off (skier about 7 m behind the transom at the centre line) that gives **about ±2–3 m**. At 15 off (about 15 m behind) it gives **about ±3–5 m**.
- At a lateral speed of about 15–17 m/s, the skier crosses both wakes in **≈ 0.25–0.5 s**. Bray-Miners' measured wake-crossing phase was 10 % of the turn, about 0.29 s [S3].

The practical approach is to find the wakes in your own data: they show as two impact spikes (vertical acceleration and roll/pitch rate) inside the pull phase.

### 1.5 Skier path numbers

| Quantity | Value | Type / source |
|---|---|---|
| Peak skier speed / boat speed | 1.14–1.35 (6 advanced amateurs, 51.5 km/h, 17.9 m rope) | measured [S3] |
| Peak skier speed, free ski (not in course) | 22.8 m/s = 82 km/h | measured [S5] |
| Pro peak speeds at 36 mph boat (WaterSki 2003 radar test of Wade Cox) | 49.8 mph @15 off, 49.3 @28, 49.7 @35, **53.5 @38**, i.e. 1.37–1.49 × boat | forum quote of a magazine [S20] |
| "Fastest" recalled | 57 mph (Andy Mapple, 39 off) = 1.58 × boat; 47 mph (Deena Mapple, 38 off, women) | forum recollection [S20] |
| "Speeds over 80 km/h observed at pro level" | > 80 km/h | review citing AWSA personal communication [S7] |
| "More than double the boat speed, > 116 km/h; ~4 g per turn" | – | Wikipedia, **uncited**; inconsistent with everything above [S24] |
| **Travel angle to the course at the wakes, pros** | **≈ 43–51°** | inference: ψ = arccos(V/v_peak) with the radar speeds. A taut rope makes the along-course speed equal the boat's at the centre line |
| Ski angle to the boat path (coaching) | "finish the turn with no more than 45 degrees of ski angle vs. the boat" | coaching, Chris Rossi [S13] |
| Wake-crossing angle (forum) | about 60° measured from helicopter footage of a champion, disputed; another poster says "usually 47–50°" | forum snippet [S21] |
| Maximum width outside the buoy | **not found**. At long line, skiers can get well outside the buoy line (rope longer than 11.5 m). From 38 off they barely clear it with the ski (§1.3). | inference |

---

## 2. Phases of a pro slalom turn and their timing

### 2.1 Vocabulary used by coaches, compared with the only measured phase model

| Coaching term (sources) | What happens | Bray-Miners IMU phase [S3] | Leggett et al. 1996 [S7] | Project owner's phases |
|---|---|---|---|---|
| **Load / pull / cut**: "hardest load between the white wash and the first wake" (Nate Smith [S12]); "build speed and edge into the centerline" (Vaughn [S16]) | Skier leans away from the boat on the pulling edge and accelerates; peak rope load just before the wakes | Exit (60–85 %), then Wake crossing (85–95 %) | Acceleration phase | (end of previous turn) |
| **Edge change / transition / release** (Smith, Stisher, Vaughn) | The ski rolls flat and onto the new edge. "The edge change is not a change in direction" (Vaughn [S16]); "keep the ski moving outward" (Smith [S12]) | Next-turn initiation (95–100 %), then roll = 0 ends the window | Start of deceleration phase: "as soon as the skier has crossed the second wake", or "2 to 3 m after the second wake" at slower speeds | Start of phase 1 |
| **Outbound swing / glide / pre-turn / arc** (Smith "more time in the pre-turn to slow down" [S11]; Rossi; Stisher "Opportunity Zone") | Ski carves an outward arc on the new edge, skier rises over the front of the ski, speed bleeds off, the skier "rides the line out" | **Approach (0–30 %)**: roll rises from 0, ski decelerates, rope load falls | Deceleration phase: weight on the front of the ski, tail unweighted | **Phase 1: pre-turn** |
| **Apex of the pre-turn / turn-in / reach** (Rossi: "I turn when I reach the apex of my pre-turn. At no other point will I get a better turn." [S14]) | Outside hand releases, the reaching arm extends, the skier "falls over" into the turn, flexes ankles and knees, tip engages | **Apex (30–60 %)**: roll peaks, rope load and speed at a minimum; "the skier begins to change their direction of travel … by the end of this phase the ski is pointed back across the wake and has fully changed direction" | Reach phase: "the ski rolls onto its inside edge even more, which in turn slows the skier down and sets her/him up for the turn" | **Phase 2: true turn** (owner's turn start) |
| **Finish / connection / hook-up** (Rossi's "Power Triangle": outside hand, outside hip, handle [S13]) | The ski comes round under the line, the skier "skis to the handle", both hands back on, acceleration starts "at the point of connection" | End of Apex, then Exit | Acceleration phase: "pulling in of the handle quickly at the end of the turn … handle … pressed against the outside hip" | End of phase 2 |

Note: the IWWF rulebook also defines a "pre-turn", but only for **trick** skiing (rotation started before the pop). It is unrelated to slalom; don't confuse the two [S1].

### 2.2 Timing

**Measured (advanced amateurs, 51.5 km/h, 17.9 m rope, 20 Hz IMU) [S3].** Phase shares of one edge-change-to-edge-change window (≈ 3 s):

| Approach | Apex | Exit | Wake crossing | Next-turn initiation |
|---|---|---|---|---|
| 0–30 % | 30–60 % | 60–85 % | 85–95 % | 95–100 % |

**Scaled to tournament speeds [inference].** This assumes pros keep the same percentages. They probably start the pre-turn a little earlier (edge change nearer the centre line), so the pre-turn is likely longer.

| Boat speed | Window | Pre-turn (approach) | True turn (apex) | Exit / acceleration | Wake crossing | NTI |
|---|---|---|---|---|---|---|
| 58 km/h (36.0 mph) | 2.55 s | ≈ 0.76 s | ≈ 0.76 s | ≈ 0.64 s | ≈ 0.25 s | ≈ 0.13 s |
| 55 km/h (34.2 mph) | 2.68 s | ≈ 0.81 s | ≈ 0.81 s | ≈ 0.67 s | ≈ 0.27 s | ≈ 0.13 s |
| 51.5 km/h (measured) | 2.87 s | ≈ 0.86 s | ≈ 0.86 s | ≈ 0.72 s | ≈ 0.29 s | ≈ 0.14 s |

- **Edge change to buoy apex: ≈ 1.0–1.3 s at 58 km/h** [inference]. This takes the apex as the middle of the "apex" phase (40–50 % of the window).
- **Effect of rope length on timing.** Coaches say the apex comes *sooner* at higher speeds and shorter ropes ("trust carried speed to reach the apex sooner", Vaughn [S16]) and that "the faster the skier travels, the sooner they must start" (Leggett [S7]). I found no measured phase timings for short lines.

### 2.3 Where the edge change happens

| Who | Edge-change location | Type |
|---|---|---|
| 6 advanced amateurs (Bray-Miners) | Roll crosses 0° *after* the wake crossing (95–100 % of the window) | measured [S3] |
| Leggett et al. 1996 | "as soon as the skier has crossed the second wake … at slower boat speeds … 2 to 3 m after the second wake" | review / coaching [S7] |
| Nate Smith | "The second wake marks the target area"; starts the transition "from the waist down … it's important to keep the ski moving outward" | coaching (own words) [S12] |
| Gordon Rathbun on Nate Smith | "He transitions early, dead center behind the boat …" (quote cut off in the snippet) | coaching, forum quote of a WaterSki article [S18] |
| Seth Stisher | Describes the transition "as you pass through the centerline of the wakes … the ski will pass through and out onto the other edge while you maintain direction" | coaching [S16] |
| Chris Rossi | "an edge change out by the buoy will not work"; "slowly roll the ski to its max at the second wake" (gates) | coaching [S14] |

**Conclusion [inference].** Elite skiers change edge between the centre line and just past the second wake; less skilled skiers do it later. With a lateral speed of about 15 m/s, the spread is only about 0.1–0.3 s. That is 10–30 samples at 100 Hz, so it is detectable.

---

## 3. Ski orientation numbers

| Quantity | Best number available | Type / source |
|---|---|---|
| **Heading (travel direction) at the wakes** | ≈ 43–51° to the course for pros; ≈ 29–42° for the amateurs of [S3] (speed ratio 1.14–1.35) | inference (§1.5) |
| **Ski angle at the finish (coaching target)** | ≤ about 45° to the boat path. Too much angle "leads to an overturn" | coaching [S13] |
| **Total heading change, edge change → edge change** | **≈ 85–110°** for pros. A sinusoidal path of half-width 12–15 m at 58 km/h gives 85–98° centre to centre; travel angles of 43–51° give 86–102°. Amateurs on long lines are probably lower (≈ 60–85°) | inference |
| Heading change split (pre-turn / true turn / exit) | ≈ 15–35° / 55–80° / 0–15° | inference, **untested** |
| **Edge (roll) angle, peak** | Subject means **44.5–59.4°**; per-ski means 48.9–54.2°. Roll integral per turn 67–109 °·s | measured, advanced amateurs [S3] |
| Edge at the wakes | Rossi: "slowly roll the ski to its max at the second wake" (gate cut). Coaches: "increase ski edge angle into the wakes" [S13] | coaching |
| Edge estimate from a balanced (coordinated) lean, tan φ = a_lat/g | 1.5 g → 56°, 2 g → 63°, 2.5 g → 68° | inference |
| **Fore-aft pitch** | **No published numbers found.** Coaching: weight to the front of the ski in the deceleration/pre-turn ("unweighting the tail") [S7]; Nate Smith rises "over the front of my ski" at the release [S12]. Forum observation: Nate can "sustain the weight back, tail stand ski attitude as the ski continues nearly straight down course to burn off speed" [S17]. Front/back weight in the turn "about 70 % front / 30 % back" (one coaching site [S27]) | coaching / forum |
| **Skid (ski heading − travel direction)** | **No published numbers for water skiing.** (Alpine skiing defines this as the "angle of attack" between the ski's long axis and its velocity, small when carving and large when skidding [S29].) | not found |
| **Rotation (yaw) rates** | Not published. The apex of a smooth sinusoidal path gives a 60–80 °/s travel-direction turn rate. Real turns are sharper, so a peak ski yaw rate of **≈ 100–250 °/s** is plausible. EDGIX marketing mock-ups show "turn speed 160–185 °/s" (sample screen, not a measurement) [S26] | inference / marketing |
| **Lateral acceleration at the apex** | Sinusoid model: 1.9–2.3 g at 58 km/h. The Macken patent records "about 1.9 g of tangential acceleration over 0.9 s" in one turn (16.16 m rope, 55 km/h) [S8] | inference / patent example |
| **Rope load** | Cutting peaks 1.41–2.74 body weights (amateurs) [S3]; 4.1 BW peak (free ski) [S5]; > 5 BW simulated for ropes < 10.75 m, slightly above "Slalom Pro Tour measurements" [S6]; forum guesses for pros of 700–800 lb [S22] | measured / model / forum |
| **Skier speed** | See §1.5 | |

**Physical picture [inference].** At the wakes, the skier travels at about 45° to the course at about 1.4–1.5 × boat speed. After the edge change, the ski keeps travelling outward but starts to arc (pre-turn). It slows and climbs up the side of the boat. At the buoy it rotates fast (true turn) to point about 45° back across the course. It then holds that angle while the rope load builds through the next pull.

---

## 4. Nate Smith and Freddie Winter

### 4.1 Facts

- **Nate Smith** (USA, born 1990).
  - Men's slalom world record **2.5 buoys @ 9.75 m (43 off), 58 km/h**, set on 7 Sep 2013. This is listed by Guinness [S9]. Wikipedia [S8w] also lists 2 @ 43 (June 2013, tying Chris Parrish's record).
  - A **3 @ 9.75 m** score at the 2017 Swiss Pro Slalom was **declined** for out-of-tolerance boat path [S8w].
  - World titles 2013, 2015, 2021, 2025, plus many Masters/Moomba titles (Wikipedia; not independently checked).
  - Skis a long ski (67" per a forum post [S17]). He was described in 2012 as skiing a stock D3 and "always light on the handle" (WaterSki Magazine via his website [S11b]).
- **Freddie Winter** (Great Britain).
  - First 43-off score in 2014: 1 @ 43, tying the European/GB record. Later a pending European record of 1.5 @ 43 (date unclear) [S19].
  - Won the 2023 Travers Grand Prix with 1 @ 9.75 m, when Nate Smith scored 0.5 on the same line (BWSW news, via snippet).
  - 2017 World Champion (podcast description [S25]); 2025 Masters champion; 2025 Waterski Pro Tour champion [S23].
  - Coaches professionally (The Boarding School, Orlando; forum snippet).

### 4.2 What characterises Nate Smith's turns

| Statement | Who says it | Type |
|---|---|---|
| Hardest load early: "between the white wash and the first wake", at about 85 % of his maximum load. At the gate, he instead loads "gradually … harder and harder all the way to the second wake", doing "the hardest work behind the boat, not off the buoy and not after the second wake" | Nate Smith [S12, S11] | own words |
| Edge change: starts "from the waist down … keep the ski moving outward". Rises "over the front of my ski", weight on the front foot, keeps back-arm pressure "through the whole transition", and "stays on the handle longer" to keep width | Nate Smith [S12] | own words |
| Pre-turn: "If you ski early and wide and ride the line out, then you have more time in the pre-turn to slow down and come back under the handle on the back side of the turn with a tight line." On the offside: "stay open … in the pre-turn" | Nate Smith [S11] | own words |
| Reach: "not pushing the handle towards the boat as I reach". The free arm swings opposite the reach. He uses the handle as a pivot and skis "hips, free hand and ski to the handle" | Nate Smith [S11b-tips] | own words |
| On his onside he would prefer "to have the ski come around just a little bit more and my shoulders not so much". In other words, he wants the ski to rotate more than his upper body | Nate Smith [S11] | own words |
| Early edge change "dead center behind the boat" | Gordon Rathbun (coach) | coaching, second-hand [S18] |
| The early edge change is "the result of the angle and load he takes into the first wake and holds through centerline". He "comes off the second wake on edge more than most" and "gets crazy angle off the ball" | forum posters | forum [S17, S18] |
| Holds a tail-down attitude "as the ski continues nearly straight down course to burn off speed before he levels the ski to accelerate". He "will turn well downcourse without panicking" | forum posters | forum [S17] |
| "Times his cross-course attack perfectly with Zero Off" (the speed control), "reducing the boat's surge" | WaterSki Magazine 2012 (via his website) | journalism [S11b] |
| Wants "to create as much angle to try to get across the wake as fast as you can", and to be "as early and as wide to the next buoy as possible" | Nate Smith (TV interview, via his website) | own words [S11b] |

**What this means for the metric [inference].** Nate's style suggests three things:
- a **large Δψ_EC** (lots of angle);
- an **early edge change** (small time from the centre line to roll = 0);
- a **long, decelerating pre-turn** (a long tail-down phase at low yaw rate), then a compact true turn.

These are testable signatures, not measurements.

### 4.3 What characterises Freddie Winter's turns

Written technique material on Freddie Winter is **scarce**. I found no tip article or transcript in which he describes his turn mechanics.
- His own words (WFLA news, via search snippet; the page refused fetching): "I pull pretty hard and I do have big turns once and a while, but the aim is to be as smooth as possible" [S23b].
- Others' descriptions: "Strong, powerful, and determined" (a coach called "Taylor", quoted in a BallOfSpray article snippet [S19]); "the fiery Brit … threw himself outside of three ball for the win" (Baseline, Masters 2025 [S23]).
- A podcast titled "SPEED & Outbound Swing // FREDDIE WINTER" exists (FPM Podcast #6, discussed on BallOfSpray). I could not access its content.

**Conclusion.** There is not enough text to say how Freddie's turns differ measurably from Nate's. The general opinion (hard pull, big turns, aiming for smoothness) should be checked against video. Freddie also coaches, so his clinic material or a direct question would be the best source.

### 4.4 Other elite context
- Coaches (Vaughn): "Pro skiers don't have the smallest turns. They have the biggest" [S16].
- Matt Rini: "The more level your shoulders are during the edge change, the more swing you get" [S15].
- Karina Nowlan: start the turn early, get the ski "going out and carving a lot sooner" [S15].
- Butterfield's "first law" (forum): the key difference among top skiers is how close the handle is to the body at the edge change [S20b].

---

## 5. Sensor-based measurements of slalom water skiing (and related)

1. **Bray-Miners 2011 (MSc thesis, University of Guelph) and Bray-Miners & Runciman 2015 (Proc. IMechE Part P, doi:10.1177/1754337114547555)** [S3, S4].
   - Sensors: MicroStrain 3DM-GX2 IMU in a box **in front of the front binding**, outputting acceleration, angular rate and an orientation matrix at **20 Hz** over an RF link. Boat GPS 1 Hz, skier GPS 5 Hz, rope load cell.
   - Subjects and conditions: 6 advanced recreational skiers (course success rates 0–89 %), 51.5 km/h, 17.9 m rope.
   - **Turn definition: "a turn started and ended when roll was equal to 0°"**. Left turn = roll > 0.
   - Reported: peak roll, integral of roll, peak and integral acceleration/deceleration, rope load, skier velocity, per left/right turn.
   - Heading was computed but **not analysed**.
   - Weak points: RF signal loss when the ski was rolled; only 20 Hz; no validation of the IMU's roll under 2–3 g loads.
2. **Suderman, Stepan & Scher 2023 (Sports Engineering 26:38, doi:10.1007/s12283-023-00432-6)** [S5]. GPS positions/velocities of boat and participant plus rope force across towed sports; slalom was a *free ski*, not a course. Slalom gave the largest normalised rope force (**4.1 BW**) and the largest speed (**22.8 m/s**).
3. **Lance 2024 (Archive of Applied Mechanics 94:435–448, doi:10.1007/s00419-023-02526-w)** [S6]. A point-mass model with water friction, lift and traverse drag. It describes the ski by pitch, heading and roll angles and simulates 52–58 km/h and 13–18.25 m ropes. Findings: minimum skier speed falls and maximum speed rises with shorter rope; tension exceeds 5 BW below 10.75 m, slightly above Pro Tour measurements. **Model, not measurement.** I could not read the full text.
4. **Patents** [S8, S8b]:
   - Macken US 5,694,337 (1997): pylon rope-angle encoder sampled at 4 kHz; turns defined by rope-angle peaks and centre-line crossings; example 16.16 m rope at 55 km/h, "1.9 g over 0.9 s".
   - Middleton US 2003/0036814 (abandoned): rope angle at the pylon; splits the path into acceleration, wake-crossing, pre-turn and turn zones by rope angle.
5. **Community and commercial work.**
   - A BallOfSpray member ("Handle Path Physics" parts 1–4) used phone and GoPro GPS/IMU telemetry and plotted skier speed and "angle of travel (0° = down the lake)" for three passes at different rope lengths. The numbers were not visible to me [S21b].
   - EDGIX ("coming 2027") advertises top speed, max angle, "turn speed" (°/s) and symmetry [S26].
   - MapMySet (GPS) advertises edge-change location and ski angle at each buoy [S26b].
   - Neither publishes definitions or validation.
6. **Alpine skiing (closest well-validated IMU turn definitions)** [S30]. Martínez et al. 2019, *Front. Sports Act. Living*:
   - "turn switch" = the moment the skis are flat (edge change);
   - detected from **extrema of the roll-axis gyroscope** after a **0.5 Hz** zero-lag low-pass (decision signal) and a **3 Hz** low-pass (fine timing);
   - consecutive switches must be 0.3–5.0 s apart;
   - carved turns were detected with precision and recall ≈ 0.995; skidded turns were harder.

   This matches Bray-Miners' roll = 0 definition and can be transferred to water skiing.

---

## 6. Implications for an IMU metric

### 6.1 Which window defines "one turn"?

| Option | Pros | Cons | Verdict |
|---|---|---|---|
| **A. Edge change → next edge change** (roll sign change, or roll-rate peak) | Crisp physical event; used by the only water-ski IMU study [S3] and by alpine research [S30]; exactly one buoy per window; in-course length is fixed by the rules (2.55 s at 58 km/h) | Includes the pull and wakes of the *next* cycle; wake bumps can cause false roll crossings | **Use as the container window** |
| B. Apex → apex (peak yaw rate) | Centred on the buoy | Net heading change ≈ 0 (the window runs from "pointing down-course" to "pointing down-course"), so useless for Δψ | Reject |
| C. Heading extremes (max outward angle → max inward angle) | Captures the whole rotation | The heading is flat during the pull, so the extreme is ill-defined | Use only as a check |
| **D. True turn (owner's phase 2)**: heading-rate knee → finish | Matches how the skier thinks about the turn | Depends on a threshold choice | **Use as a sub-window inside A** (see §7) |

### 6.2 Expected range [inference]

- **Δψ_EC ≈ 85–110° for pros**, ≈ 60–90° for club skiers on long lines.
- Δψ_true ≈ 55–80°.
- Peak |ψ̇| ≈ 100–250 °/s.
- Peak roll ≈ 45–65°.
- In-course window length ≈ one buoy interval (2.55 / 2.68 / 2.84 s at 58 / 55 / 52 km/h).

Turns that fall far outside these ranges should be reviewed before being trusted. All numbers need checking against the first on-water data and video.

### 6.3 Why yaw-only is wrong on edge, and why the Euler formula is robust

With p, q, r = ski-frame roll, pitch and yaw rates and φ, θ = roll and pitch (Z-Y-X Euler angles):
- the world heading rate is **ψ̇ = (q sin φ + r cos φ)/cos θ**;
- the real fore-aft pitch rate is **θ̇ = q cos φ − r sin φ**.

For a ski rotating purely about the vertical while on edge (q = ψ̇ cos θ sin φ, r = ψ̇ cos θ cos φ):

| Edge φ | Fraction of ψ̇ on the yaw gyro r (= cos φ) | Fraction appearing on the "pitch" gyro q (= sin φ) | Yaw-only under-reads by |
|---|---|---|---|
| 20° | 0.94 | 0.34 | 6 % |
| 45° | 0.71 | 0.71 | 29 % |
| 50° | 0.64 | 0.77 | 36 % |
| 60° | 0.50 | 0.87 | 50 % |
| 65° | 0.42 | 0.91 | 58 % |

Consequences:
1. A ski-frame yaw integral (∫ r dt) **under-reads the heading change by roughly a third to a half** in the on-edge part of the turn. Example: the project's current `net_yaw_deg` and the default `channel="yaw"` detector in `ski_core.py` work on the ski-frame rate, while `estimate_orientation` already computes the Euler heading `yaw_rel_deg`.
2. The ski-frame **"pitch rate" in a turn is mostly turning, not pitching.** Any pitch metric must use θ̇ or the estimated θ, never raw q.
3. The Euler projection is **forgiving of roll errors**. With a roll error δ, the computed ψ̇ for a pure vertical rotation becomes ψ̇·cos δ: δ = 10° costs 1.5 %, δ = 20° costs 6 %. Errors are larger only when the ski is also pitching fast (∂ψ̇/∂φ = θ̇/cos θ). Pitch enters through 1/cos θ: 1.5 % at 10°, 6 % at 20°.
4. **The roll estimate itself is the hard part.** In a balanced, carved turn the measured specific force points roughly along the ski normal, so an accelerometer-only roll reads near 0° while the true edge is 50–60°. The project's complementary filter already ignores the accelerometer when | |a| − 1 g | is large, which is the right idea. During the pre-turn glide, though, |a| can be near 1 g while the ski is still accelerating sideways. Use a long time constant, and gate on low |ω| as well. Over a single 2.5 s window, gyro integration alone is accurate: a 0.5 °/s bias gives about 1.3°.

### 6.4 Normalisation (can turns be compared across rope lengths and skiers?)

- **Per unit time is not needed in the course.** The window length is fixed by the course (41 m ÷ boat speed), so Δψ and the mean heading rate carry the same information. In free skiing, windows vary; report both Δψ and the window duration.
- **Rope length does not set the cycle; it changes the shape.** Physics suggests Δψ_EC ≈ 2·arccos(V/v_peak) (§1.5). Heading change therefore tracks **cross-course speed and width**, not rope length directly. Comparing skiers or lines fairly needs skier speed: add a GPS of 10 Hz or better, or use video.
- **Ratios like Δψ / (max outward angle + max inward angle) are not useful.** They are about 1 by construction.
- **Useful dimensionless numbers to test against foot pressure [inference]:**
  - **f_true = Δψ_true / Δψ_EC**, the share of rotation done in the true turn. A compact, late turn should have high f_true and a high peak ψ̇.
  - **Sharpness = peak |ψ̇| ÷ (Δψ_EC / T_window)**.
  - **Overshoot** = heading beyond the final cross-course heading, then given back. Coaches link this to "too much angle" [S13].
  - **Speed retention**: needs GPS. Over a single turn, ∫ a_x dt along the ski is only a rough substitute.
- **Comparing within one skier** (same speed, same line, same side) is the cleanest first step. Report left and right turns separately: onside and offside differ, and Bray-Miners found significant dominant/non-dominant differences [S3].

### 6.5 Pitfalls

1. **Wake impacts.** Two impact spikes per cycle fall right where elite skiers change edge. They create roll and pitch rate spikes and short |a| peaks, which can cause **false roll zero crossings**. Use hysteresis (roll must exceed about ±15–20° on each side before a new edge counts) and a minimum spacing between edge changes of about 0.8–1.0 s in the course. Alpine practice is 0.3–5 s.
2. **Falls.** Very large rates, tumbling, and the ski upside down or under water. Flag windows with gyro saturation (the firmware flags this; full scale ±2000 dps), |ω| > about 1000 °/s, |a| > about 8 g, or a pitch/roll outside plausible ranges. Bray-Miners also excluded near-falls by observation [S3].
3. **Non-course segments.** Deep-water start (ski pitched steeply nose-up), gate pull-out, the boat turn-around (a slow ~180° heading change over many seconds) and coasting. Only analyse windows whose length matches the buoy interval when skiing the course.
4. **Spray and water.** These do not affect the IMU itself, but RF links fail under water and immersion can disturb the magnetometer readings. Bray-Miners lost RF signal at high roll [S3]. The project logs to on-board memory, which avoids this.
5. **Body versus ski.** The ski IMU sees only the ski. Upper-body rotation (shoulders kept "square" or "facing down course", Smith [S12]) is invisible, which is good for a ski-turn metric. It does mean "how the skier turned" ≠ "how the ski turned". Smith himself wants "the ski [to] come around … more and my shoulders not so much" [S11].
6. **Mounting.** A yaw misalignment between the IMU box and the ski does not affect Δψ. Roll or pitch misalignment mixes the axes, so apply the mounting calibration first. At the edge change the roll rate is high, so a 5° pitch misalignment leaks noticeable roll rate into the yaw channel.
7. **Magnetometer.** Bindings, fin screws and the boat can distort it, so don't rely on it for heading within a turn. Gyro integration over 2.5 s is better. The magnetometer can at most correct slow drift across a pass.
8. **Sample rate.** At 100 Hz, a 0.75 s true turn has about 75 samples, which is enough. Low-pass before differentiating, but **integrate the unfiltered (bias-corrected) gyro** so that rotation is not lost.

---

## 7. Pre-turn vs turn: where to start the measurement

The project owner splits each buoy turn into:
- **(1) Pre-turn:** after the wakes the ski rolls onto the new edge and arcs out toward the buoy.
- **(2) True turn:** the skier sinks and lets the ski come round the buoy.

The turn is defined to start at (2). This matches the coaching vocabulary closely:

- **Names.**
  - Phase 1 is called the *edge change / transition / release*, then the *pre-turn*, *outbound swing*, *glide* or *arc* (Smith, Rossi, Stisher, Vaughn). Leggett et al. call it the *deceleration phase*; Bray-Miners call it the *approach*.
  - Phase 2 is called the *turn-in*, *reach*, *apex* or "falling over" into the turn (Rossi). Leggett et al. call it the *reach phase*; Bray-Miners call it the *apex*.
  - The end is called the *finish*, *connection* or *hook-up* ("Power Triangle", Rossi), then the *acceleration phase* (Leggett).
- **What marks the change from pre-turn to turn (coaching).**
  - Rossi: "I turn when I reach the apex of my pre-turn. At no other point will I get a better turn" … "At apex, think about just falling over so smooth that the rope never feels you come on to it" [S14].
  - Leggett: the outside hand comes off the handle and "the ski rolls onto its inside edge even more, which in turn slows the skier down and sets her/him up for the turn" [S7].
  - Forum coaching: "At the apex when you reach full arm extension, flex the ankle forward and let your inside hip move towards the next buoy" [S31].
  - So the transition is **maximum width and reach, one hand releasing, ankles and knees flexing (the owner's "sink"), more edge, and the tip engaging**. It is the moment the outbound swing has used up its speed.
- **Typical timing [inference from S3 scaled to the course; untested for pros or short line]:**
  - pre-turn ≈ **0.75–0.8 s**;
  - true turn ≈ **0.75–0.8 s**;
  - edge change → buoy apex ≈ **1.0–1.3 s** (58 km/h);
  - finish → next edge change ≈ 0.9–1.0 s (exit, wakes, next-turn initiation).

  Coaches say the apex comes sooner at faster speeds and shorter lines [S16, S7].
- **What ends the turn.**
  - Bray-Miners: the apex phase ends when "the ski is pointed back across the wake and has fully changed direction" (≈ 60 % of the window), followed by rope load rising [S3].
  - Coaching: the outside hand and hip reconnect to the handle and acceleration starts "at the point of connection" [S13, S7].
  - Rossi's ideal: "you cannot tell where the finish of the turn and start of the acceleration zone starts" [S13].
- **What a ski-mounted IMU should see at the pre-turn → turn transition [inference unless noted].**
  1. **A heading-rate "knee".** |ψ̇| has the same sign as the coming turn from the edge change onward. It stays modest in the pre-turn (≈ 20–50 °/s; the ski arcs but "maintains direction"), then climbs steeply. The angular acceleration ψ̈ peaks there.
  2. **A second rise in roll.** After the edge change, roll settles at a moderate value on the new edge, then increases again to its peak (Bray-Miners: peak roll in the apex phase [S3]; Leggett: "rolls onto its inside edge even more" [S7]).
  3. **Peak longitudinal deceleration** (Bray-Miners: "peak deceleration occurs during the turn apex phase" [S3]).
  4. **Ski-normal acceleration** rises from about 1 g towards about 2 g as the path tightens. A short **dip at the "sink"** is plausible but **unverified**; the ski accelerometer sees the ski, not the body. The **planned foot-pressure sensors should show the sink more clearly**: a brief drop in total force, then a rise, with a front-foot share rising if the skier drives the tip (coaching claims ~70/30 [S27]).
  5. **Nose pitch.** Expect a nose-down change if the skier moves forward to engage the tip, or a prolonged nose-up attitude in a "tail stand" style (Nate Smith [S17]). This is skier-specific, and **must be read from the Euler θ, not the raw pitch gyro**, which is dominated by turning at 50–60° roll.
- **Recommended measurement [inference, to validate with video on 10–20 turns].**
  1. Find edge changes (container window, §6.1 A).
  2. Inside each window, compute world-frame ψ(t) by integrating ψ̇.
  3. **Turn start t_knee** = first time after the edge change when |ψ̇| ≥ 35 % of that window's peak |ψ̇|. **Turn end t_finish** = first time after the peak when |ψ̇| < 35 % of the peak.
  4. Report Δψ_pre = ψ(t_knee) − ψ(t_EC), Δψ_true = ψ(t_finish) − ψ(t_knee), Δψ_exit, their durations, peak ψ̇, and time from t_EC to peak ψ̇.
  5. The three parts always add up to Δψ_EC, so threshold choices move rotation between phases but never change the total. Check sensitivity at 25 % and 50 %.
  6. As a cross-check on t_knee, use the time of maximum ψ̈ before the peak, or the roll "second rise".

---

## Key numbers

| # | Quantity | Value | Unit | Source | Type | Confidence |
|---|---|---|---|---|---|---|
| 1 | Course length, gate to gate | 259 (±¼ %) | m | S1 Diagram 1; S2 Appendix | rule | high |
| 2 | Entrance gate → buoy 1; buoy 6 → exit gate | 27 (±½ %) | m | S1, S2 | rule | high |
| 3 | Buoy-to-buoy along course | 41 (±½ %) | m | S1, S2 | rule | high |
| 4 | Skier buoy offset from centre line | 11.5 (±1 %; mean of six ≥ 11.48) | m | S1, S2 | rule | high |
| 5 | Gate buoy offset / boat guide offset | 1.25 (±5 %) / 1.15 (±10 %) | m | S1, S2 (letter mapping is my reading) | rule | high / medium |
| 6 | Pre-gates before entrance gates | 55 (±½ %) | m | S1, S2 | rule | high |
| 7 | Boat-path deviation triggering reride review | 20 | cm | S1 | rule | high |
| 8 | Boat speed, men / women open | 58 (36.0) / 55 (34.2) | km/h (mph) | S1 14.01; S2 10.06 | rule | high |
| 9 | Ideal full-course time at 58 / 55 km/h | 16.08 / 16.95 (IWWF window ±0.08 s) | s | S1 14.03; S2 chart | rule | high |
| 10 | Gate → buoy 1 time at 58 km/h | 1.68 (1.64–1.71) | s | S1 | rule | high |
| 11 | Buoy interval (one turn) at 58 / 55 / 52 km/h | 2.545 / 2.684 / 2.838 | s | from 1–3, 8 | inference | high |
| 12 | Rope lengths 15 → 43 off | 18.25, 16.00, 14.25, 13.00, 12.00, 11.25, 10.75, 10.25, 9.75 (then 9.50, 9.25) | m | S1 10.04; S2 | rule | high |
| 13 | Rope tolerance | ±15 cm (≥ 14.25 m), ±7.5 cm (≤ 13 m); measured handle to loop at 20 kg | – | S1, S2 | rule | high |
| 14 | Pylon height above water | 0.65–1.20 | m | S1 10.01 c | rule | high |
| 15 | Rope shorter than buoy offset from | 38 off (11.25 m) | – | geometry | inference | high |
| 16 | Wake crest offsets behind boat (43 off / 15 off) | ≈ ±2–3 / ±3–5 | m | physics estimate | inference | **low** |
| 17 | Turn window definition, roll = 0 to roll = 0 | ~3 s at 51.5 km/h | s | S3 | measured | high |
| 18 | Phase shares (approach / apex / exit / wake / NTI) | 0–30 / 30–60 / 60–85 / 85–95 / 95–100 | % | S3 | measured (amateurs) | medium |
| 19 | Peak ski roll per turn | 44.5–59.4 | ° | S3 | measured (amateurs) | medium |
| 20 | Integral of roll per turn | 67–109 | °·s | S3 | measured (amateurs) | medium |
| 21 | Peak skier speed / boat speed | 1.14–1.35 | – | S3 | measured (amateurs) | medium |
| 22 | Pro peak speed at 36 mph boat | 49–54 (Cox), 57 (A. Mapple) | mph | S20 | forum quote of radar | low–medium |
| 23 | Max participant speed, free ski | 22.8 | m/s | S5 | measured | medium |
| 24 | Peak rope load, cutting | 1.41–2.74 | body weights | S3 | measured (amateurs) | medium |
| 25 | Peak rope load, free ski | 4.1 | body weights | S5 | measured | medium |
| 26 | Rope tension at ropes < 10.75 m | > 5 | body weights | S6 | model | low–medium |
| 27 | Travel angle at the wakes, pros | 43–51 | ° | from rows 21–22 | inference | medium |
| 28 | Coaching max ski angle at finish | ≈ 45 | ° | S13 (Rossi) | coaching | medium |
| 29 | Heading change edge change → edge change, pros | 85–110 | ° | geometry and speeds | inference | medium–low |
| 30 | Peak ski yaw rate in the turn | ≈ 100–250 | °/s | kinematics; S26 mock-up | inference | low |
| 31 | Lateral acceleration at the apex | ≈ 1.9–2.3 | g | sinusoid model; S8 example 1.9 g | inference / patent | medium–low |
| 32 | Pre-turn / true-turn duration at 58 km/h | ≈ 0.76 / 0.76 | s | row 18 × row 11 | inference | low–medium |
| 33 | Edge change → buoy apex at 58 km/h | ≈ 1.0–1.3 | s | rows 18, 11 | inference | low–medium |
| 34 | Yaw-gyro share of heading rate at 50° / 60° roll | 0.64 / 0.50 | – | Euler kinematics | inference (exact maths) | high |
| 35 | Heading error from a 10° roll error (Euler method) | ≈ 1.5 | % | Euler kinematics | inference (exact maths) | high |
| 36 | Nate Smith hardest load | between white water and first wake, ~85 % of max | – | S12 | coaching (own words) | medium |
| 37 | Men's world record | 2.5 @ 9.75 m, 58 km/h (N. Smith, 2013) | buoys | S9 | record list | high |
| 38 | Front/back foot weight in the turn | ≈ 70/30 | % | S27 | coaching (one source) | low |
| 39 | Alpine turn-switch detection | roll-gyro extrema, 0.5 Hz / 3 Hz LP, 0.3–5 s spacing | – | S30 | measured (alpine) | high (for alpine) |

---

## Could not verify / open questions

- Any measured ski **heading change, yaw rate, pitch or skid** in water-ski slalom. This is the biggest gap, and this project could be the first to publish one.
- Freddie Winter's own technique descriptions (podcasts and clinics not accessible as text).
- The full Rathbun quote on Nate Smith's edge change; the original WaterSki article was not found.
- The BallOfSpray helicopter-footage angle claim (≈ 60° vs 47–50°) and the "Handle Path Physics" speed and angle plots (snippets only).
- Wake width and position behind tournament boats (no source).
- Maximum skier width outside the buoy per rope length (no source).
- Whether the IWWF 2026 rules changed any tolerance; I used the 2018 IWWF and 2024 AWSA texts. The AWSA record chart's full-course window (15.92–16.22 s) differs from IWWF 2018 (16.00–16.16 s).
- The side of the course on which buoy 1 lies in the official drawing.

---

## Sources

- **S1** IWWF, *Tournament Water Ski Rules 2018*: Rule 10 (boats, pylon 10.01 c, towlines 10.04), Rule 14 (slalom: 14.01 speeds, 14.03 boat times, 14.06 miss), Diagram 1 "Official Slalom course (2016)". PDF mirror: https://www.motorowodniacy.org/dokumenty/narciarstwo_wodne/tournament_water_ski_rules_-_iwwf_2018.pdf (2021 edition listed at http://www.iwsf.com/rules/2021/World%20Waterski%20Rules%202021.pdf, not reachable).
- **S2** USA Water Ski & Wake Sports, *AWSA Official Tournament Rules*, 27 Jan 2024: 10.02 Slalom Course, 10.06 speeds and scoring matrix, 10.07 boat path, Appendix "Official Slalom Course", rope chart, slalom timing charts. https://assets.contentstack.io/v3/assets/blteb7d012fc7ebef7f/blta31a03e702b63637/AWSARuleBook.pdf
- **S3** Bray-Miners, J. (2011), *Biomechanical Performance Factors of Slalom Water Skiing*, MSc thesis, University of Guelph. https://atrium.lib.uoguelph.ca/xmlui/handle/10214/2878 (PDF: https://atrium.lib.uoguelph.ca/bitstreams/89d68fcc-a842-40b4-9a16-42b6eb082b06/download)
- **S4** Bray-Miners, J. & Runciman, R.J. (2015), "Biomechanics of slalom water skiing", *Proc. IMechE Part P*, doi:10.1177/1754337114547555. Record: https://lida.sport-iat.de/twm/Record/4034107
- **S5** Suderman, B.L., Stepan, L.L. & Scher, I.S. (2023), "Examining differences in kinematics and boat loading patterns in towed water sports", *Sports Engineering* 26:38, doi:10.1007/s12283-023-00432-6. Abstract: https://lida.sport-iat.de/ta/Record/4084068?lng=en
- **S6** Lance, B. (2024), "Modelling of slalom waterskiing", *Archive of Applied Mechanics* 94:435–448, doi:10.1007/s00419-023-02526-w. https://link.springer.com/article/10.1007/s00419-023-02526-w (abstract and snippets only)
- **S7** Leggett, S.H., Kenney, K. & Eberhardt, T. (1996), "Applied Physiology of Water-Skiing", *Sports Medicine* 21(4):262–276. https://www.grivettedesigns.com/wp-content/uploads/2019/02/Physiology-of-Water-Skiers.pdf
- **S8** Macken, J.A., US Patent 5,694,337 (1997), "Water ski performance analysis method and apparatus". https://patents.google.com/patent/US5694337
- **S8b** Middleton, P., US 2003/0036814 A1, "Slalom water-ski training and monitoring system for on-water use". https://patents.google.com/patent/US20030036814A1/en
- **S8w** Wikipedia, "Nate Smith (water skier)". https://en.wikipedia.org/wiki/Nate_Smith_(water_skier)
- **S9** Guinness World Records, "Waterskiing slalom (men)". https://www.guinnessworldrecords.com/world-records/waterskiing-slalom-(men)
- **S10** USA Water Ski, *AWSA Towboat Manual*. https://assets.contentstack.io/v3/assets/blteb7d012fc7ebef7f/blt4a416b52d27beb81/AWSATowboatManual.pdf
- **S11** WaterSki / Boating Magazine (2016), "Nate Smith's Top Slalom Tips". https://boatingmag.com/nate-smiths-top-slalom-tips/
- **S11b** Nate Smith website, news page (quotes WaterSki Magazine 2012 awards and a WTHR TV interview). https://www.natesmith43.com/news
- **S11b-tips** SkiAll6 (2014), "Nate Smith's 4 Tips To Better Turns". https://www.skiallsix.com/articles/nate-smith/nate-smiths-4-tips-to-better-turns
- **S12** SkiAll6 (2014), "Nate Smith's Cross-Course Attack / The Perfect Water Ski Slalom Release". https://www.skiall6.com/articles/nate-smith/the-perfect-water-ski-slalom-release
- **S13** Chris Rossi, "The Power Triangle", SkiAll6. https://www.skiall6.com/articles/chris-rossi/the-power-triangle
- **S14** Chris Rossi, "The Keys To Slalom Gates" and "Slalom Vision", SkiAll6. https://www.skiall6.com/articles/chris-rossi/the-keys-to-slalom-gates ; https://www.skiall6.com/articles/chris-rossi/slalom-vision
- **S15** Boating Magazine (2012), "Water Ski Tips from the Pros" (Moore, Cox, Rini, Nowlan). https://boatingmag.com/features/2012/07/05/water-ski-tips-from-the-pros/
- **S16** USA Water Ski, Instructional Articles (Seth Stisher "The Opportunity Zone", "Gates Can Make Or Break You"; Corey Vaughn "Ski By Faith; Not By Sight", "How Much Is Too Much?"). https://www.usawaterski.org/instructional-articles
- **S17** BallOfSpray, "Why is Nate Smith so good" (search snippets only). https://www.ballofspray.com/forums/topic/31042-why-is-nate-smith-so-good/
- **S18** BallOfSpray, "Early edge change" (snippet quoting Gordon Rathbun in WaterSki). https://www.ballofspray.com/forums/topic/31286-early-edge-change/
- **S19** BallOfSpray articles on Freddie Winter (snippets): "Freddie Winter joins 43 off club with 1 at 43" https://ballofspray.com/articles.html/freddie-winter-joins-43-off-club-with-1-at-43-r2026 ; "The untold story of Freddie Winter" https://www.ballofspray.com/articles.html/the-untold-story-of-freddie-winter-r2081/ ; "Monte Carlo skier Freddie Winter sets pending European record" https://ballofspray.com/articles.html/monte-carlo-skier-freddie-winter-sets-pending-european-record-r2424
- **S20** BallOfSpray, "Are G's a figment of our imagination" (snippet quoting the 2003 WaterSki radar test). https://ballofspray.com/forums/topic/35964-are-gs-a-figment-of-our-imagination
- **S20b** BallOfSpray, "Handle Tight – Tight Line – Why??? (Butterfield's First Law of Slalom)". https://www.ballofspray.com/forums/topic/25464-handle-tight-tight-line-why-butterfields-first-law-of-slalom/
- **S21** BallOfSpray, "Slalom Rope Angles" (snippet: helicopter footage ≈ 60°, reply 47–50°). https://www.ballofspray.com/forums/topic/35273-slalom-rope-angles/
- **S21b** BallOfSpray, "Slalom Ski (Handle) Path Physics" parts 3–4 (snippets). https://www.ballofspray.com/forums/topic/51981-slalom-ski-handle-path-physics-part-3/ ; https://ballofspray.com/forums/topic/53323-slalom-ski-handle-path-physics-part-4
- **S22** BallOfSpray, "Force Loads… a small sampling of results" (estimates only). https://www.ballofspray.com/forums/topic/33425-force-loadsa-small-sampling-of-results/
- **S23** Baseline Waterski: Masters 2025 report https://www.baselinewaterski.com/?p=506575 ; Travers Grand Prix 2025 / Pro Tour title https://www.baselinewaterski.com/?p=507188
- **S23b** WFLA, "Freddie Winter eyes more slalom championships when competition resumes" (snippet only, fetch refused). https://www.wfla.com/news/florida/freddie-winter-eyes-more-slalom-championships-when-competition-resumes/
- **S24** Wikipedia, "Water skiing" (uncited speed and g claims). https://en.wikipedia.org/wiki/Water_skiing
- **S25** The Water Ski Podcast, EP40 "Ski Talk with Freddie Winter (Part 1)" (description only). https://link.chtbl.com/TWSP-EP40-BOS
- **S26** EDGIX product page (marketing sample values). https://edgix.app/
- **S26b** MapMySet product page. https://mapmyset.com/
- **S27** Virtual Water Ski Coach (2018), "Get Your Weight Forward! Part 2". https://virtualwaterskicoach.com/2018/get-your-weight-forward-part-2/
- **S28** Rabaud, M. & Moisy, F. (2013), "Ship wakes: Kelvin or Mach angle?", *Phys. Rev. Lett.* 110:214503. https://arxiv.org/pdf/1304.2653
- **S29** Alpine ski "angle of attack" definition (via search snippet). https://pmc.ncbi.nlm.nih.gov/articles/PMC7739813/
- **S30** Martínez, A. et al. (2019), "Development and Validation of a Gyroscope-Based Turn Detection Algorithm for Alpine Skiing in the Field", *Front. Sports Act. Living*. https://pmc.ncbi.nlm.nih.gov/articles/PMC7739568
- **S31** BallOfSpray, "How to initiate the turn" / "Let the ski finish the turn" (snippets). https://www.ballofspray.com/forums/topic/32468-how-to-initiate-the-turn/ ; https://www.ballofspray.com/forums/topic/43979-let-the-ski-finish-the-turn/
