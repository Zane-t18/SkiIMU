# Slalom ski models: D3 NEO III, D3 ION 4, Radar Vapor Pro Build

Research notes for (a) drawing an honest 3D shape of the rider's ski on the dashboard and (b) giving per-turn advice that depends on the ski.
Compiled 2026-12-22 from manufacturer pages, dealer listings, forum and review snippets, and measurements of manufacturer product images.
**No on-water data from this project were used. Every "tendency" below is a hypothesis to test, not a measured result.**

## Evidence labels used in this document

| Label | Meaning |
|---|---|
| **[MFR]** | Manufacturer claim (D3 or Radar website, PDF, image). Marketing, not independent testing. |
| **[MFR-spec]** | Number published by the manufacturer (size chart, fin chart, binding chart). Treated as reliable. |
| **[DEALER]** | Retailer copy. Often repeats manufacturer text; sometimes adds numbers not found on the manufacturer site. |
| **[RIDER]** | Opinion of a reviewer, coach or forum rider. Anecdotal; small samples; often an older model year. |
| **[MEAS]** | Measured in this research from manufacturer images (method in the Rendering section). |
| **[EST]** | Reasoned estimate. No published value found. |

Forum posts on BallOfSpray block automated page fetching (HTTP 403). The [RIDER] items from that site were read through search-engine result summaries, not the original pages, so their wording may be paraphrased. They are marked "(snippet)" in the source list.

---

## 1. Summary

* **Names and model years (current as of Dec 2026).**
  * **D3 NEO III**: the name D3 uses ("NEO 3" at some dealers). Launched for the 2025 season and still D3's current NEO.
  * **D3 ION 4**: D3's name (not "ION IV"). Dealers sell it as a 2026 ski. D3 says it keeps the **exact shape and geometry of the ION III** and changes only the carbon layup. So ION III shape information applies to the ION 4.
  * **Radar Vapor Pro Build**: Radar's site calls it "Pro Build Vapor" or "Vapor Pro"; dealers write "Vapor Pro Build". The **2027 model** (on sale since mid-2026) is a **completely new shape** by Matt Rini. The 2026 model is still widely sold. This document uses the **2027** shape and notes where 2026 differs.
* **Overall shape.** All three are narrow tournament skis with almost the same planform. At 66" they are about **173–174 mm wide at the widest point**, which sits **about 63–65 % of the length from the tail**. They taper to a roughly 60 mm square-ish tail with rounded or chamfered corners. Radar publishes the max width ([MFR-spec]); D3 does not, so the D3 widths are [MEAS] estimates from photos (±4 %). Where they differ is in the details that drive turning: tail width, forebody width, bevels, tunnel depth and rocker. Those are described only in words, without numbers.
* **Character in one line each.**
  * **NEO III**: "quickest turning ski in D3 history". Wider forebody, narrow tail, higher rocker. Made for **aggressive skiers who move forward over the ski**. Fast rotation into angle at the buoy. [MFR]
  * **ION 4**: "traditional shape", **balanced stance over the centre**. Widest tail and shallowest tunnel in the D3 line (ION III data). Cross-course speed with **round, carved, symmetrical turns**; "intuitive and forgiving". [MFR]
  * **Vapor Pro Build 2027**: narrower forebody, slightly wider tail, steeper sidewalls, and a 7-inch flat spot in the tunnel rocker behind the rear ankle ("Forward-Drive Geometry"). **Rolls onto edge early**, carries cross-course speed "with minimal input", and keeps the **tip engaged through the finish**. Made for skiers who drive forward aggressively. [MFR]
* **Advice consequence.** The same IMU observation can mean different things on different skis. For example, a nose-up pitch spike at the finish (tip rising out of the water as the turn ends) is a stance fault the NEO III punishes through its narrow tail. On the Vapor it means the rider is fighting a ski designed for tip-down drive. On the ION 4 it is a balance error on a ski meant to be ridden centred (Section 7). The planned **front/back foot-pressure split will probably have a different "best" value for each ski**. Analyse each ski separately; don't pool them.

---

## 2. D3 NEO III

### 2.1 Sizes and rider ranges [MFR-spec]
Sizes on the product page: **64", 65", 66", 67", 68"**. The current D3 size chart starts at 65" ("up to" weights), so the 64" is unconfirmed. [1][3]

| Length | 30 mph / 48 km/h | 32 mph / 52 km/h | 34 mph / 55 km/h | 36 mph / 58 km/h |
|---|---|---|---|---|
| 65" (1651 mm) | up to 145 lb (66 kg) | up to 150 lb (68 kg) | up to 155 lb (70 kg) | up to 160 lb (73 kg) |
| 66" (1676 mm) | 130–160 lb (59–73 kg) | 135–165 lb (61–75 kg) | 140–170 lb (64–77 kg) | 145–175 lb (66–79 kg) |
| 67" (1702 mm) | 160–185 lb (73–84 kg) | 165–190 lb (75–86 kg) | 170–195 lb (77–88 kg) | 175–200 lb (79–91 kg) |
| 68" (1727 mm) | 185 lb + (84 kg +) | 190 lb + (86 kg +) | 195 lb + (88 kg +) | 200 lb + (91 kg +) |

The 2025 D3 chart (ION III | NEO III) gave 65" as 115–160 lb by speed; the European dealer metric chart gives 52–73 kg. [4][9] D3: "skier ability, line length and individual style may affect recommendation". Lighter skiers in a size range may move bindings forward, heavier skiers back. [6]

### 2.2 Geometry
* **Plan form [MFR]:** "Wider front / narrower tail. Provides forward support with reduced resistance for quick rotation." "Slightly wider forebody provides added support as you move forward and over the ski during the pre-turn and through the apex." "Narrow Tail Geometry – allows the ski to rotate instantly into angle." [1]
* **Width [MEAS]:** max width ≈ **0.1035 × length** (≈ 173.5 mm at 66", ±4 %). Widest point ≈ **64 % of length from the tail**. Outline in Section 6. The "wider front / narrower tail" difference from the ION 4 is **smaller than the photo resolution** (about ±1.5 mm half-width). A dealer description ranks D3 tail widths ION III (widest) > NRG R4 > NEO 2 (narrowest). [12]
* **Rocker [MFR]:** "Higher Rocker Profile – encourages fast, clean turn initiation at each buoy." No numbers.
* **Tunnel [MFR]:** "Optimized Tunnel Concave – promotes width in the course without unwanted excess of speed in the turns."
* **Bevels [MFR]:** "Progressive Bevel Angle – adds depth, stability, and smooth tracking through the finish of the turn." "Bevel Angle Design – helps maintain an upright, balanced stance over the ski." The tail bevel "becomes progressively larger and rounder". [1][9]
* **Construction:** hand-built carbon ski, made in the USA. Core and layup not published. Machine-screw inserts (D3/Reflex patterns), Accuset three-point fin block. [1]
* **Tip and tail shape [MEAS]:** elliptical rounded nose; square-ish tail (~60 mm wide at 66") with rounded corners.

### 2.3 Fin and binding defaults [MFR-spec] (D3 fin chart: "NEO III / NEO 2") [6]
Binding = distance from the back of the **front boot's heel** to the **tail**.

| Size | Long/Shallow (preferred): length / depth / DFT | Short/Deep (alternative): length / depth / DFT | Wing (30–34 mph / 36 mph) | Front binding |
|---|---|---|---|---|
| 64" | 6.925 / 2.450 / .725" | 6.865 / 2.470 / .715" | 8° / 8° | 28 3/8" |
| 65" | 6.925 / 2.455 / .730" | 6.870 / 2.475 / .720" | 8° / 8° | 28 7/8" |
| 66" | 6.930 / 2.460 / .735" | 6.875 / 2.480 / .725" | 8° / 8° | 29 3/8" (746 mm) |
| 67" | 6.940 / 2.465 / .740" | 6.880 / 2.485 / .730" | 8° / 8° | 29 7/8" |
| 68" | 6.950 / 2.470 / .745" | 6.885 / 2.490 / .735" | 8° / 8° | 30 3/8" |

### 2.4 Design intent and turn character
* **[MFR]** "Quickest turning slalom ski in D3 history, built for skiers who attack the course with intensity and demand immediate response." "Engineered for aggressive turns, high swing, and powerful cross-course moves." "Strong angle at the buoy and converts that direction into acceleration behind the boat." "Width without excess speed… move wide and early, establish angle efficiently, and arrive at the next buoy with space." "Identical performance on both onside and offside turns." [1]
* **Who it suits [MFR]:** skiers who "ski aggressively into the turn", "seek maximum angle and swing", "want rapid edge-to-edge response", "prefer a dynamic, high-energy feel". Advanced to expert. [1]
* **[RIDER] (snippets):**
  * A Neo 2 rider who demoed the Neo III found it "very similar", with an easy switch and a stable platform. [33]
  * A poster who watched a pro on the Neo III at a tournament said it turned well on both sides. The pro reportedly felt he "looked better on his ION, but the NEO kept him going when he got in trouble", which suggests the NEO is forgiving when late. [33]
  * Older NEO (1/2) riders called it a stable, forgiving platform and "much less work behind the boat". One felt the Neo was a bit looser in the turns and needed more patience from edge change to the buoy. [34]
  * No magazine or BallOfSpray formal review of the NEO III was found.
* **Stance it rewards:** forward and up over the ski into the pre-turn and apex, using the wider forebody ([MFR]). The narrow tail means rotation comes easily, so tail-pushing should not be needed ([EST], from general principles).
* **Typical tuning (D3 fin guide, applies to all D3 skis) [6][7]:**
  * Ski overturns or takes too much angle across the wakes: move the fin backward and/or add depth.
  * Difficult to initiate the turn: less depth and/or fin forward.
  * Too much tip out of the water on onside turns: fin backward.
  * Too much ski in the water on the offside: shorter fin length.
  * At most one change, ≤ 0.020" (fin guide) or ≤ 0.005" (fin chart note), per ride.

### 2.5 Notable riders
D3 brand athletes on the 2025 Waterski Pro Tour slalom ski-brand leaderboard: **Freddie Winter, Nate Smith, Samantha Stadlbaur**. [36] Which D3 model each rides was **not verified**. Wikipedia lists Nate Smith as sponsored by D3. [40]

---

## 3. D3 ION 4 (shape = ION III)

### 3.1 Sizes and rider ranges [MFR-spec] [2][3]
Sizes: **62.5" Junior, 64", 65", 66", 67", 68"**.

| Length | 30 mph / 48 km/h | 32 mph / 52 km/h | 34 mph / 55 km/h | 36 mph / 58 km/h |
|---|---|---|---|---|
| 62.5" JR | up to 110 lb (50 kg) | up to 110 lb | up to 120 lb (54 kg) | up to 120 lb |
| 64" (1626 mm) | up to 120 lb (54 kg) | up to 125 lb | up to 130 lb | up to 135 lb (61 kg) |
| 65" (1651 mm) | 115–145 lb (52–66 kg) | 120–150 lb (54–68 kg) | 125–155 lb (57–70 kg) | 130–160 lb (59–73 kg) |
| 66" (1676 mm) | 130–160 lb (59–73 kg) | 135–165 lb (61–75 kg) | 140–170 lb (64–77 kg) | 145–175 lb (66–79 kg) |
| 67" (1702 mm) | 160–185 lb (73–84 kg) | 165–190 lb (75–86 kg) | 170–195 lb (77–88 kg) | 175–200 lb (79–91 kg) |
| 68" (1727 mm) | 185 lb + | 190 lb + | 195 lb + | 200 lb + |

### 3.2 Geometry
* **Shape [MFR]:** "Retains the exact proven shape and geometry as the ION III but introduces an advanced new carbon layup." "Ski Profile – Traditional Shape – best ridden in a balanced stance over the center of the ski." [2]
* **Width [MEAS]:** max width ≈ **0.1032 × length** (≈ 173 mm at 66", ±4 %), widest ≈ **65 % of length from the tail**. Within measurement error it has the same outline as the NEO III. A 2021 D3-sourced forum summary called the earlier ION a "narrower body / traditional shaped ski" compared with the NRG R2. [RIDER]
* **Tail [MFR/DEALER, ION III]:** "Widest tail in the D3 slalom line." ION 4: "Tail Geometry – provides support and drive while maintaining control." [2][13]
* **Tunnel [MFR/DEALER, ION III]:** "Shallowest of the D3 slalom line which promotes good cross-course speed." ION 4: "Tunnel Concave – promotes excellent cross-course speed and efficient glide." [2][13]
* **Rocker [MFR]:** "Multiple Stage – optimizes the sweet spot, balance, and rotation into and out of the turn." [2]
  * One dealer only: for the ION III, D3 "shifted the key rocker component of the ski from under the heel of the front boot to under the toes of your rear foot, creating a fulcrum further back in the ski", giving a bigger "work space". [10] The pivot point would then be roughly 0.70–0.74 m from the tail on a 66" ([EST]).
* **Bevels [MFR]:** "The larger soft tail bevels allow the back of the ski to move smoothly through the turn in harmony with the tip." [2]
* **Construction [MFR]:** new carbon layup "engineered for faster response and explosive rebound" (dealer wording [11]). It "initiates turns more instantly, builds angle sooner… maintains stability under heavy load". Hand-built in the USA. The Junior model has a softer overall flex. Core and layup details are not published.
* **Tip and tail shape [MEAS]:** like the NEO III: elliptical nose, square-ish tail with rounded corners.

### 3.3 Fin and binding defaults [MFR-spec] ("ION 4 / ION III / ION 2 / ION") [6]

| Size | Length | Depth | DFT (flat) | Wing 30–34 / 36 mph | Front binding |
|---|---|---|---|---|---|
| 62.5" | 6.910" | 2.445" | .735" | 8° / 8° | 27 3/4" |
| 64" | 6.925" | 2.450" | .740" | 8° / 8° | 28 1/2" |
| 65" | 6.930" | 2.455" | .745" | 8° / 8° | 29" |
| 66" | 6.935" (176.1 mm) | 2.465" (62.6 mm) | .750" (19.1 mm) | 8° / 8° | 29 1/2" (749 mm) |
| 67" | 6.940" | 2.470" | .755" | 8° / 8° | 30" |
| 68" | 6.945" | 2.475" | .760" | 8° / 8° | 30 1/2" |

Compared with the NEO III's long/shallow settings, the ION's are 0.005" longer and 0.005" deeper. Its DFT is 0.015" larger, which puts the fin slightly further forward, and its binding sits 1/8" further forward.

### 3.4 Design intent and turn character
* **[MFR]** "Maintains the speed needed for powerful outbound cast off the wakes", "same signature symmetry on both onside and offside turns". "As you approach the buoy, the ski naturally begins its rotation sooner and more decisively, **establishing maximum angle before loading the line**." "Powerful, clean offside turns while dynamically building angle on the onside." "The front section provides balance and control as you accelerate off the wake into the pre-turn, while the tail tracks cleanly." The ION III is claimed to have run "more 41off / 10.25 m passes than any other ski". [2]
* **Who it suits [MFR]:** skiers who "ride balanced over both feet", "have a technical, rhythm-focused style", "prefer carving turns on both sides". "Intuitive and forgiving — yet capable of elite-level performance." [2]
* **[RIDER] (snippets):**
  * ION 4 thread: "generally the same shape, bevels, etc. as the ION 3 but… all-new carbon"; "very equal turns on both sides… more forgiving and responsive"; "pull out felt easy". [32]
  * ION 3: "quite a bit faster and way easier to turn" (from an ION-S); "low cross-course effort… very equal on/offside turns". [31]
  * Older ION vs 2020/21 Vapor Pro: "the D3 is slower but a better turning ski"; "the ION had the speed of the Radar but far more predictable". [30]
* **Stance it rewards:** centred, "balanced over both feet", rhythmic, with a progressive carve. [MFR]
* **Typical tuning:** same D3 fin rules as Section 2.4.

### 3.5 Notable riders
D3 2025 Pro Tour brand athletes as in 2.5. [36] D3 claims the ION III's record of 41-off passes [MFR]; the specific riders and models are **not verified**.

---

## 4. Radar Vapor Pro Build (2027; notes on 2026)

### 4.1 Sizes and rider ranges [MFR-spec] [14]
2027 Pro Build sizes: **65", 66", 67", 68", 69.5"**. Earlier Vapors also came in 63.5" ([18] boot chart). Radar gives one speed band for all sizes: **32–36 mph (52–58 km/h), terrain "Course"**. One dealer lists "34–36". [21]

| Length | Recommended weight | Max width [MFR-spec] | Surface area [MFR-spec] |
|---|---|---|---|
| 65" (1651 mm) | 110–145 lb (49–65 kg) | 6.749" (171.4 mm) | 344.841 in² (Radar) / 344.05 in² (dealer); 344.05 fits the scaling of the other sizes, so 344.841 is probably a typo |
| 66" (1676 mm) | 125–180 lb (56–81 kg) | 6.853" (174.1 mm) | 354.71 in² (2288 cm²) |
| 67" (1702 mm) | 160–200 lb (73–91 kg) | 6.957" (176.7 mm) | 365.54 in² (2358 cm²) |
| 68" (1727 mm) | 180–220 lb (82–100 kg) | 7.061" (179.3 mm) | 376.54 in² (2429 cm²) |
| 69.5" (1765 mm) | 200 lb + (90 kg +) | 7.217" (183.3 mm) | 393.33 in² (2538 cm²) |

Max width ÷ length is exactly 0.1038 for every size, and area ÷ length² is 0.0814. **Radar scales one shape uniformly**, so the 66" outline can be scaled to any size. Dealer pages for the **2026** model show the same width and area table, which conflicts with the 2027 change described below (see Unverified).

### 4.2 Geometry
* **2027 shape [MFR]:** "A completely new shape creates a more stable, predictable platform that rolls earlier, establishes direction sooner, and continues moving through the finish of the turn." "Working from the tip back, Matt Rini refined the relationship between sidewall angle, tunnel shape, and surface area." [15]
* **Increased surface area [MFR]:** "more balanced and stable" in the gate glide; "more support and predictability as you approach the buoy". [14]
* **Increased sidewall angle [MFR]:** "narrowed the running surface, allowing the ski to roll onto a higher edge angle earlier and more consistently." [14]
* **Forward-Drive Geometry [MFR]:** "A slightly wider tail and narrower forebody help keep your weight and momentum over your feet… we've incorporated a **7-inch flat spot in the tunnel rocker, directly behind your rear ankle**, encouraging you to find a more aggressive balance point." [14] Also: "A flat section of tunnel rocker behind your rear heel helps the ski maintain direction under load, creating one continuous path from apex to edge change." [15]
* **Size of the change [DEALER]:** forebody narrower by **2.5 mm (0.100")**, tail wider by **1.25 mm (0.050")**. [24][25] **[MEAS] check:** Radar's own 2026 and 2027 CAD base renders [20] show the 2027 is **≈1.7–2.6 mm narrower at 55–70 % from the tail**, **≈1.1–1.6 mm wider at 5–10 %** (tail), and **≈2–6 mm wider at 85–95 %** (a fuller, blunter tip, consistent with "increased surface area" and "greater tip engagement").
* **Bevel [DEALER]:** "a consistent bevel angle running through the length of the ski" (the bevel's width changes with thickness, its angle does not). A dealer interview says the front bevels are slightly sharper and the tail bevels milder. [25]
* **Rocker [MFR/DEALER]:** top (tip) rocker + bevel rocker + tunnel (centre) rocker. Flatter tail, "more level underneath the skier with a more consistent tip height". [15][25] No numbers.
* **2026 model (for comparison) [DEALER]:** "blends three unique, complementary rocker lines"; redesigned "Attitude-Control Tunnel"; "sharp bevel up front… softer bevel through the tail". [21][22]
* **Construction [MFR]:** 2027 Pro Build: **M-100 core (100 kg/m³)**, **Textreme spread-tow carbon**, bio resin, "closed-chain construction", made at the Radar Lab. 2026 Pro Build: PMI core, Textreme carbon, **carbon rods for zonal flex**, True Feel base, Enduro tip/tail. Lower Vapor builds (Lithium 80 kg/m³ core; Graphite machined polyurethane core) are described as progressively calmer and more damped. [14][16][21]
* **Tip and tail shape [MEAS]:** broad, blunt rounded nose (blunter than the D3s and than the 2026 Vapor); square tail with chamfered corners (~60 mm wide at 66"). Widest point ≈ **62.7 % of length from the tail**, i.e. about at the front boot's toes.

### 4.3 Fin and binding defaults [MFR-spec] (2027 Vapor fin chart [17]; "Boot" = front-boot heel to tail [18])

| Size | Long/Shallow: boot / depth / length / DFT / wing | Short/Deep: boot / depth / length / DFT / wing |
|---|---|---|
| 65" | 29 / 2.47 / 6.945 / .725 / 8° | 28 7/8 / 2.495 / 6.825 / .735 / 8° |
| 66" | 29.5 (749 mm) / 2.47 (62.7 mm) / 6.945 (176.4 mm) / .730 (18.5 mm) / 8° | 29 3/8 / 2.495 / 6.825 / .74 / 8° |
| 67" | 30 / 2.47 / 6.945 / .735 / 8° | 29 7/8 / 2.51 / 6.83 / .74 / 8° |
| 68" | 30.5 / 2.47 / 6.950 / .745 / 9° | 30 3/8 / 2.51 / 6.83 / .745 / 8° |
| 69.5" | 31 / 2.47 / 6.955 / .745 / 9° | 30 7/8 / 2.51 / 6.835 / .75 / 8° |

(The long/shallow row is labelled "69", the short/deep row "69.5".) 2024–2026 Vapor boot positions are the same as the 2027 long/shallow column. [18]

### 4.4 Design intent and turn character
* **[MFR]** "Rewards intent, rewards aggression, and carries speed with minimal input." "Efficient through the wakes, precise into the finish, and composed under load." "For skiers pushing the limits of what's possible." "A steeper sidewall angle allows the ski to roll earlier… while greater tip engagement keeps it moving through the finish rather than asking the skier to force the rotation." "Rolls into the turn earlier and creates stronger tip-down drive out of the finish… more space off the second wake." [14][15][16]
* **[DEALER/video]** Waterskiers World (an Australian Radar dealer), 2027 first set: "sets angle like no other Vapor but the big change is how smooth it swings off the second wake as you edge change." [26]
* **[RIDER] (snippets; mostly older Vapors):**
  * 2026 demos: easier than the 2024 "to carve smoothly from apex to lean"; "rolls onto edge easily and comes around quickly without overturning"; "more ski in the water through the wake and turns". One rider described "two gears": slower and stable in the turn, then it takes off once on edge. [29]
  * 2024 review: the offside "does not tail slide or smear through the apex"; the onside is "fast, sharp and symmetrical"; "closest thing to a ski with onside turn mechanics on both sides". [27]
  * 2018 review: onside turns "basically fool proof"; on the **offside the skier must drive forward and arc in early, or the ski stalls**. [28]
  * Brand feel: Radar skis "require very little input to create cross course speed". [35]
  * Older ION vs Vapor comparisons: Radar faster, D3 easier or more predictable in the turn. [30]
* **Who it suits:** advanced, competitive course skiers at 32–36 mph who move forward and commit ([MFR]). Rider reports suggest it is less forgiving of a back-seat stance on the offside ([RIDER], older models).
* **Typical tuning:** Radar gives two fin families (long/shallow and short/deep) and per-size boot positions. Radar's own tuning guide text was not found. The D3 cause-and-effect rules in Section 5 are general physics of the adjustable fin and apply in principle.

### 4.5 Notable riders
Radar athletes on the 2025 Pro Tour slalom brand leaderboard: **Joel Poland, Paige Rini, Whitney McClintock Rini**. [36] Radar's team page also lists Matt Rini (the Vapor's designer), Stephen Neveu, Carter Eaton, Jason McClintock, Jamie Calhoun, Cole Giacopuzzi and others. [19] Which build and year each athlete rides was **not verified**.

---

## 5. General principles: how slalom-ski design changes the turn

Sources: D3 fin guide [7], Waterskiers World buyer's guide [37], Radar and D3 product text, coaching snippets [38][39]. Statements are general tendencies; each ski blends several features, so one feature never predicts the whole ride.

| Feature | More of it does… | Less of it does… | Turn "style" it pushes toward |
|---|---|---|---|
| **Overall width / surface area** | more lift, earlier planing, stable glide, more deceleration in the turn, slower rotation, more forgiving | quicker edge change, tighter and more aggressive radius, less support | wide = smooth/predictable; narrow = quick/aggressive [37] |
| **Wide forebody** (NEO III) | supports the skier moving forward; tip engages without diving | (narrow forebody, Vapor 2027) weight stays over the feet, less tip lift, rolls easily | forward-stance, tip-driven entry |
| **Wide tail** (ION 4; Vapor 2027 slightly) | tail support and lift through the finish, holds speed, resists sinking and sliding, rounder finish | (narrow tail, NEO III) tail sinks and pivots: fast rotation "into angle", but can wash out or over-rotate | wide = carve-and-finish; narrow = pivot/rotate |
| **Rocker (curve)** | tighter radius, quicker initiation, more deceleration | flatter: faster, more directional stability, longer radius, harder to make angle [37] | high = quick-turning; flat = speed/glide |
| **Flat-spot / fulcrum position** | sets where the ski pivots. Rearward fulcrum (ION III) = more "work space"; flat behind the rear ankle (Vapor 2027) = holds direction under load and rewards a forward balance point | n/a | where the rider should stand |
| **Bevel sharpness / sidewall angle** | sharp: more grip, tracks and holds angle, less forgiving. Steeper sidewall = narrower running surface, rolls to a high edge earlier (Vapor 2027) | soft/round: rolls easily, releases or smears, allows small corrections; big soft tail bevels let the tail follow the tip (ION 4) | sharp front + soft tail = carve in, release out |
| **Tunnel / concave depth** | deeper: more hold and bite, controls speed, more responsive edge set | shallower: glide and cross-course speed (ION) | deep = grip/control; shallow = speed |
| **Flex / construction** | stiff carbon, light PMI core: responsive, more rebound ("pop" out of the turn), transmits chop | softer or heavier core: damped, forgiving (Junior ION, Vapor Graphite) | stiff = lively; soft = calm |
| **Length (within the chart)** | longer: more stability, lift, easier starts, slower turns | shorter: quicker, rewards aggressive technique | – |
| **Fin depth** | more stability and holding power | easier to turn; a cure for slow edge changes | [7] |
| **Fin length** (leading edge forward) | drives the tip **down on the offside** | raises the tip | [7] |
| **Fin DFT** (fin moved forward) | lifts the tip, drops the tail on the **onside**; easier to start angle across the wakes | (fin back) drives the tip down, raises the tail; calms an over-turning ski | [7] |
| **Wing angle** (6–10°) | slows the ski more into the turns | carries more speed into the turn | [7][37] |
| **Binding forward** | more tip engagement, quicker turn | (back) more tail, more stable, tip rises | D3: lighter skiers in a size range forward, heavier back [6] |

**How a coach would change the message by ski type** ([EST], built from the above and the manufacturers' "who it suits" text):
* **Tip-supported, narrow-tail "attack" ski (NEO III):** "Move forward and up over the front foot through the pre-turn; the forebody will hold you. Let the ski rotate; don't add back-foot push. Get stacked again quickly for the load." Common fault: over-rotation and a sinking tail when the skier is behind.
* **Traditional balanced ski (ION 4):** "Stay centred over both feet, keep a rhythm, make a progressive edge change, and let the ski carve a round turn; the tail will follow the tip." A slightly longer, rounder turn is normal, not a fault. Common fault: forcing rotation with the back foot, which makes the turn unpredictable.
* **Forward-drive speed ski (Vapor Pro 2027):** "Roll early and decisively off the second wake. Control speed before the ball (the ski carries speed). Drive the hips forward through the load so the tip stays engaged." Common fault: sitting back on the offside, so the ski stalls and the tip rises.

---

## 6. Rendering table (shapes only, no graphics)

### 6.1 Method
1. **Radar Vapor Pro Build 2027:** outline traced from **Radar's own orthographic CAD base render** of the 2027 Vapor [20]. Scaled to the published 66" max width (6.853" = 174.1 mm). Checks: the CAD width/length ratio is 0.1045 vs 0.1038 published (0.7 % off), and the area fill ratio is 0.800 vs 0.784 from the published area (2 % off).
2. **D3 NEO III and ION 4:** outlines traced from D3's straight-down top and base product photos [8] (about 1350 px long, 1.24 mm/px). Top and base photos disagree by about ±3.5 % on width/length; averaging them reproduced Radar's published ratio to 0.5 % when tested on Radar's own photos. Absolute width uncertainty is about **±4 % (±3.5 mm half-width)**. The size photographed is unknown, so widths are scaled as a fraction of length; Radar's chart shows widths do scale this way.
3. Stations are **% of overall length from the tail**. Values are **half-widths** (centreline to edge) in mm for a **66" ski (overall length 1.676 m)**. To draw another size, scale all numbers by length/66" (both directions).

### 6.2 Plan form, 66" (1.676 m), half-width in mm

| Station (from tail) | 0 % (tail end) | 1 % | 10 % | 25 % | 40 % | 55 % | 70 % | 85 % | 95 % | 98 % | 99 % | 100 % (tip end) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **Radar Vapor Pro Build 2027** [MEAS from MFR CAD + MFR-spec width] | 17 | 30.5 | 43.0 | 60.7 | 77.9 | 86.2 | 87.0 | 80.9 | 59.4 | 46.3 | 40.4 | 0 (blunt round nose, see 6.3) |
| **D3 NEO III** [MEAS from photos, ±3.5 mm] | 16 | 29.5 | 42.4 | 59.4 | 76.1 | 84.2 | 86.4 | 79.9 | 58.1 | 41.6 | 33.1 | 0 (elliptical nose) |
| **D3 ION 4** [MEAS from photos, ±3.5 mm] | 17 | 30 | 42.5 | 59.3 | 75.7 | 84.9 | 85.9 | 78.8 | 58.4 | 42.1 | 33.6 | 0 (elliptical nose) |

* **Max half-width and position:** Vapor 87.0 mm at 62.7 %; NEO III ≈ 86.7 mm at ≈ 64 %; ION 4 ≈ 86.5 mm at ≈ 65 %.
* **Optional "intended difference" for D3 (illustrative only, label it so):** D3 describes the NEO III as wider in front and narrower at the tail than the ION. The photos cannot resolve this. If the renders should show it, add **at most +1.5 mm** NEO half-width at 75–95 % and subtract **at most 1.5 mm** at 0–20 % (or the reverse for the ION).
* **2026 Vapor (if the rider has one) [MEAS, Radar CAD]:** same as 2027 except about −0.6 to −0.8 mm half-width at 5–10 %, +0.9 to +1.3 mm at 55–70 %, −1 mm at 85 % and −3 mm at 95 %, with a more pointed nose (98 %: ≈ 40 mm; 99 %: ≈ 33 mm).

### 6.3 Ends, side profile and parts

| Item | Radar Vapor Pro 2027 | D3 NEO III | D3 ION 4 | Basis |
|---|---|---|---|---|
| **Tail shape** | square transom ≈ 32–35 mm flat; chamfered corners reaching ≈ 29 mm half-width 12 mm in from the end; slightly wider than 2026 | square-ish, rounded corners (r ≈ 12–15 mm), narrow | square-ish, rounded corners, widest tail of the D3 line (difference from the NEO below photo resolution) | [MEAS] + [MFR] |
| **Nose shape (half-width at 5 / 20 / 40 mm from tip end)** | 24 / 42 / 48 mm: blunt, full nose | 23 / 35 / 45 mm: elliptical | 23.5 / 35.5 / 45 mm: elliptical | [MEAS] |
| **Tip rise** (height of the tip end above the base line) | **≈ 45 mm** (range 35–60), rising over the front ≈ 20 % (start ≈ 80 % from tail) | **≈ 50 mm** (D3: "higher rocker") | **≈ 45 mm** | **[EST]**, no published value |
| Suggested curve | z = H·((s − 0.80)/0.20)² for s > 0.80 (s = station fraction) | same | same | [EST] |
| **Tail kick** | ≈ 0–3 mm (flat tail; 7" flat in the tunnel rocker behind the rear ankle, ≈ 0.30–0.48 m from tail) | ≈ 5 mm over the last 10 % | ≈ 5 mm over the last 10 % (multi-stage rocker; key rocker under the rear-foot toes ≈ 0.70–0.74 m) | **[EST]** |
| **Thickness** | ≈ 22 mm under the bindings, ≈ 10 mm at the tail end, ≈ 8 mm at the tip end | same | same | **[EST]** |
| **Bottom** | tunnel (concave) ≈ 3–5 mm deep along the middle; bevelled lower edges (constant angle, 2027) | tunnel "optimised"; progressive tail bevel | shallowest D3 tunnel; large soft tail bevels | depth **[EST]**, character [MFR] |
| **Fin (66", default)** | leading edge 176.4 mm from tail, depth 62.7 mm, trailing edge 18.5 mm from tail, wing 8° | 176.0 / 62.5 / 18.7 mm, wing 8° | 176.1 / 62.6 / 19.1 mm, wing 8° | [MFR-spec]; fin outline shape **[EST]** (straight-down blade ≈ 157 mm chord at the base, ≈ 62 mm deep) |
| **Front boot heel** | 749 mm from tail (29.5") | 746 mm (29 3/8") | 749 mm (29.5") | [MFR-spec] |
| **Rear foot** | rear heel ≈ 0.43 m, rear toes ≈ 0.72 m from tail (double boots or rear toe plate) | same | same | **[EST]** |

For the dashboard: draw only the outline, side profile, fin and boot positions. No logos or graphics. Label the D3 shapes "shape estimated from photos (±4 %)" and all side-profile values "estimated". **The best upgrade is to measure the rider's own ski** with a tape measure at these stations, and its tip rise with a straightedge on a flat floor. Real measurements would replace every [EST] in this table.

---

## 7. Advice implications (IMU-observable tendencies)

**Read this first.** These are **predictions from design descriptions and a few rider opinions. None have been checked against data.** The differences between three elite tournament skis are smaller than the effects of rider technique, speed, rope length, fin setup and water. Use them as **priors for what to look at**, and validate each one with video and recordings before telling a rider anything.

Metric names follow `python/DEFINITIONS.md`: peak yaw / heading rate, duration, yaw-peak phase, thirds, net heading change, edge angle, **nose pitch (+ = nose up)**, longitudinal acceleration, peak |a|, consistency (CV), left/right comparison.

**Onside or offside from the sign of yaw ([EST], check with video):** +yaw is a left turn. For a **left-foot-forward** rider, right turns (−yaw, the 2-4-6 buoys) are **onside** (toe-side) and left turns (+yaw) are **offside**. For a right-foot-forward rider it is the other way round.

### 7.1 Expected tendencies per ski

**D3 NEO III**
1. **Fast, compact rotation at the apex:** higher peak heading rate and shorter turn duration than an ION 4 for the same net heading change. The yaw-rate peak is sharp and narrow. (Basis: "quickest turning", narrow tail, higher rocker [MFR].)
2. **Needs forward pressure from pre-turn to apex:** nose pitch level or slightly nose-down into the apex. A **nose-up spike with a deceleration spike** near the apex suggests the rider is behind and the narrow tail is sinking. (Wider forebody "support as you move forward" [MFR]; narrow-tail physics [EST].)
3. **Over-rotation risk:** heading keeps changing after the rate peak, then a short opposite-sign yaw as the rider straightens to load. The net heading exceeds the rider's usual value. (D3 fin guide: "ski overturns… move fin back / add depth".)
4. **Controlled entry speed, strong exit:** moderate deceleration into the turn followed by clear forward acceleration after the apex. ("Width without excess speed", "converts direction into acceleration" [MFR].)
5. **Symmetric:** left and right peak rates and durations similar ([MFR] + one [RIDER] observation).

**D3 ION 4**
1. **Rounder, more progressive turn:** lower and broader yaw-rate peak, rate spread more evenly across the thirds, longer duration for the same net heading. (Traditional shape, widest D3 tail, soft tail bevels "in harmony with the tip" [MFR].)
2. **Rotation before load:** the heading-rate peak should come **before** the peak |a| (line load). ("Establishing maximum angle before loading the line" [MFR].)
3. **Centred stance:** nose pitch stays near level through the whole turn. Large pitch swings either way point to a stance error rather than ski behaviour. ("Balanced stance over the center" [MFR].)
4. **Glide and cross-course speed:** smaller deceleration between turns and a sustained acceleration out of the turn. (Shallowest tunnel [MFR]; "low cross-course effort" [RIDER].)
5. **Predictable and symmetric:** low turn-to-turn CV and small left/right differences ([MFR], [RIDER]).

**Radar Vapor Pro Build 2027**
1. **Early, fast roll onto a high edge:** after the edge change, edge angle rises quickly and peaks early in the pre-turn; high roll rate at the edge change. (Steeper sidewall, "rolls earlier" [MFR].)
2. **Carries speed with little input:** the least deceleration across the course of the three; a risk of arriving at the ball fast. Watch for a **late, large deceleration** before the apex and a **sharp |a| spike at reload** (slack line, then a jerk). ([MFR]; "two gears" [RIDER].)
3. **Tip-engaged finish:** nose pitch level or slightly down through the finish. **Nose-up at the finish while heading rate collapses**, especially on the offside, matches the known "stall" failure. ("Greater tip engagement… stronger tip-down drive" [MFR]; 2018 offside "stalls" [RIDER].)
4. **Continuous apex-to-edge-change path:** heading rate decays smoothly into the edge change, with little "dead time" between the end of one turn and the next roll. ("One continuous path from apex to edge change" [MFR]; "smooth swing off the second wake" [DEALER].)
5. **No offside tail slide:** smooth offside yaw-rate profile without secondary spikes or vibration bursts at the apex ([RIDER], 2024 model).

### 7.2 Same observation, different advice

| Observation in IMU data | On a NEO III | On an ION 4 | On a Vapor Pro 2027 |
|---|---|---|---|
| **Nose-up pitch spike at apex or finish** (tip rises) | Rider behind; the narrow tail is sinking. "Move forward over the front foot in the pre-turn; trust the forebody." If it persists on the onside: D3 says fin back. | Off-centre (sitting back) on a ski built for a centred stance. "Stay centred; let the wide tail carry the finish; don't push the tail." | Fighting a ski designed for tip-down drive. "Drive hips forward through the load; aim for a more aggressive balance point (Radar's stated intent)." Check bindings are at the Radar setting, not further back. |
| **Long turn, low peak heading rate** (wide, slow turn) | Unusual for this ski; the rider is probably not committing to the forebody. "Attack the entry; move forward earlier." | Partly normal (round carve). Act only if net heading is short or deceleration is large: "earlier, progressive edge change; patience". D3 fin fix if hard to initiate: less depth or fin forward. | Usually a late or tentative roll. "Roll earlier and decisively off the second wake; the ski sets angle early if you let it." |
| **Very high peak rate then counter-rotation** (over-rotation) | Expected failure mode. "Less back-foot push; stay forward and stacked." Tune per D3: fin back and/or more depth. | Unexpected; suggests forcing rotation with the back foot. "Carve, don't pivot." | Unexpected (2026 riders: "comes around without overturning"). Check for back-foot pivoting or wrong fin settings. |
| **Large deceleration spike before the apex** (ski stops) | Acceptable if followed by a strong exit; otherwise check for tip-up (rider back). | Unusual for a glide-oriented ski; check body position and a late, hard edge set. | Classic offside stall. "Drive forward and arc in early on the offside." |
| **Onside/offside asymmetry** (peak rate or duration differs > ≈ 15–20 % between sides; placeholder threshold) | Ski is marketed as symmetric, so look at rider technique; the onside may need more forward movement. | Same; D3 stresses "onside angle building" as the side to watch. | Older Vapors were weaker on the offside; if the offside is weaker, the forward-drive cue above applies. |
| **Slow edge change** (long time between turns, low roll rate) | Should be rapid ("edge-to-edge response"); a slow one means a passive rider. D3 fin fix: less depth or fin forward. | Moderate is fine (rhythm ski); flag only if it is getting longer over the pass. | The ski rolls easily (steep sidewall), so a slow change means the rider isn't moving across or forward. |
| **High vibration (|a| noise) in the finish** | Possible tail washing (narrow tail). | Less expected (stable tail). | Stiff, responsive layup transmits chop; compare with water conditions before blaming technique. |

### 7.3 Implication for the foot-pressure study (hypotheses for when the sensors exist)
* **NEO III:** the most efficient turns probably show **more front-foot pressure** from the pre-turn to the apex.
* **ION 4:** probably closest to **balanced (≈ even)** through the turn.
* **Vapor Pro 2027:** probably **forward bias through the finish and the edge change**, with the rear foot supported by the flat spot under load.
* **Consequence:** fit the "pressure split vs turn efficiency" relationship **per ski** (or include the ski as a factor). Don't pool turns from different skis, and don't use one ski's optimum to coach a rider on another ski.

---

## 8. Sources

Read directly unless marked (snippet) = read only through search-engine summaries (page blocked automated fetching or was rate-limited).

1. D3 NEO III product page – https://www.d3skis.com/product-p/10205a.htm
2. D3 ION 4 product page – https://www.d3skis.com/product-p/10010a.htm (and 62.5" ION 4 Junior: https://www.d3skis.com/product-p/10005.htm)
3. D3 slalom size chart, imperial (ION 4 / MAX / NEO III) – https://www.d3skis.com/v/siteFiles/D3-Slalom-Size-Imperial.pdf
4. D3 2025 size chart (ION III / NEO III) – https://www.d3skis.com/v/siteFiles/2025-D3-Slalom-trick-jump-Size-Imperial.pdf
5. D3 slalom skis list – https://www.d3skis.com/SlalomSkis-s/119.htm
6. D3 slalom ski recommended fin and binding settings – https://www.d3skis.com/v/siteFiles/D3-Fin-Settings.pdf
7. D3 fin adjustment instructions (2/15/19) – https://www.d3skis.com/v/sitefiles/Fin%20Adjustment%20Instructions%2011.13.18.pdf
8. D3 product photos used for outlines – https://www.d3skis.com/v/vspfiles/photos/10205A-2.jpg, …/10205A-3.jpg, …/10010A-2.jpg, …/10010A-3.jpg
9. Hotwater.cc NEO III (dealer; metric chart, bevel text) – https://www.hotwater.cc/d3-neo3.html
10. Performance Ski & Surf, D3 ION III (dealer; rocker-shift text) – https://perfski.com/products/d3-ion-iii-slalom-ski (snippet)
11. Performance Ski & Surf, D3 ION 4 (dealer) – https://perfski.com/products/d3-ion-4-slalom-ski (snippet)
12. Craig Cohoon Watersports, D3 NRG R4 page (dealer; tail-width ranking ION III > R4 > NEO 2) – https://craigcohoon.co.uk/product/2018-d3-evo-slalom-ski-blue-2558-2559-2709-2710-2783-2784-2793-2795-2984/
13. Dealer ION III copy ("widest tail", "shallowest tunnel") – https://miaminautique.com/products/d3-ion-iii-blank-w-fin and [10] (snippet)
14. Radar, Pro Build Vapor product page (2027; size chart, features) – https://radarskis.com/products/vapor-pro-build-cloud
15. Radar, 2027 Vapor page – https://radarskis.com/2027-vapor
16. Radar, Vapor Graphite and Vapor Lithium pages (2027 shape text, same size chart) – https://radarskis.com/products/vapor-graphite, https://radarskis.com/products/vapor-lithium
17. Radar, 2027 Vapor fin settings image – https://radarskis.com/asset/6abaaf53e6c31/VAPOR-FIN-PLACEMENT-02.webp (from https://radarskis.com/finsettings)
18. Radar, boot placement – https://radarskis.com/bootplacement
19. Radar, team – https://radarskis.com/team
20. Radar CAD base renders 2026 vs 2027 – https://radarskis.com/asset/6a90840843a8c/2026-VAPOR-PHOTO-2-2.png, https://radarskis.com/asset/6a908359e597d/2027-VAPOR-PHOTO-2-2-copy.png; product photos …/6a4eacaeb2afb/RADAR-SKIS-VAPOR-PRO-1-2027-BASE.webp, …/6a4eacb5beb7e/RADAR-SKIS-VAPOR-PRO-1-2027-TOP.webp
21. WakeHouse, 2026 Vapor Pro Build listings – https://www.wakehouse.com/products/radar-vapor-pro-build-slalom-ski-2026-textreme-steel.html, https://www.wakehouse.com/products/radar-vapor-pro-build-slalom-ski-2026-textreme-race-red.html
22. Coast Watersports, 2026 Vapor Pro Build – https://www.coastwatersports.co.uk/radar-vapor-pro-build-textreme-waterski-2026-steel-p-27563.html
23. Waterskis.com, 2027 Vapor Pro Build – https://waterskis.com/radar-vapor-pro-build-water-ski-textreme-cloud/
24. Skiforce, 2027 Vapor Lithium (forebody −2.5 mm, tail +1.25 mm) – https://skiforce.com/collections/waterski-blank-mens/products/radar-vapor-lithium-slalom-waterski (snippet)
25. Performance Ski & Surf, 2027 Vapor Pro Build (consistent bevel angle, level ride, tip height) – https://perfski.com/products/radar-2027-vapor-pro-build-textreme-cloud-white (snippet); BallOfSpray post by the same dealer after an interview with Radar – https://www.ballofspray.com/profile/8361-perfski/ (snippet)
26. Waterskiers World (dealer), "2027 Radar Vapor Pro Build – First Set and Review", YouTube, 2026-08-10 (description text) – https://www.youtube.com/watch?v=Hain92CB8r0
27. BallOfSpray, 2024 Radar Vapor Review – https://www.ballofspray.com/articles.html/2024-radar-vapor-review-r3861/ (snippet)
28. BallOfSpray, 2018 Radar Vapor Review – https://www.ballofspray.com/forums/topic/41967-2018-radar-vapor-review/ (snippet)
29. BallOfSpray threads on the 2026 Vapor – https://www.ballofspray.com/forums/topic/54552-happy-vapor-day/, https://www.ballofspray.com/forums/topic/55356-switch-to-new-vapor (snippet)
30. BallOfSpray, "Comparing D3 Ion vs. 2020/2021 Radar Vapor Pro" – https://www.ballofspray.com/forums/topic/47567-comparing-d3-ion-vs-20202021-radar-vapor-pro/ (snippet)
31. BallOfSpray, "D3 ion 3" – https://www.ballofspray.com/forums/topic/52961-d3-ion-3/ (snippet)
32. BallOfSpray, "D3 Ion 4" – https://www.ballofspray.com/forums/topic/55154-d3-ion-4/ (snippet)
33. BallOfSpray, "Anyone tried or heard anything about the D3 NEO lll?" – https://www.ballofspray.com/forums/topic/54322-anyone-tried-or-heard-anything-about-the-d3-neo-lll/ (snippet)
34. BallOfSpray, "D3 Neo – Anyone Riding It?" – https://www.ballofspray.com/forums/topic/50171-d3-neo-anyone-riding-it/ (snippet)
35. BallOfSpray, "What makes Radar skis feel so different?" – https://www.ballofspray.com/forums/topic/53853-what-makes-radar-skis-feel-so-different/ (snippet)
36. Waterski Pro Tour, 2025 slalom ski-brand leaderboard (final) – https://www.waterskiprotour.com/ski-brand-leaderboard
37. Waterskiers World, Slalom Ski Buyer's Guide (dealer) – https://waterskiersworld.com.au/pages/slalom-ski-buyers-guide
38. Boating Magazine / WaterSki, "Nate Smith's Top Slalom Tips" (2016) – https://boatingmag.com/nate-smiths-top-slalom-tips/
39. BallOfSpray coaching threads on tip rise and weight forward – https://ballofspray.com/forums/topic/37742-tip-rise-end-of-turn (snippet)
40. Wikipedia, Nate Smith (water skier) – https://en.wikipedia.org/wiki/Nate_Smith_(water_skier) (snippet)

---

## 9. Unverified items and open questions

1. **Tip rise, tail kick, thickness, tunnel depth, bevel size** for all three skis are **estimates**. No manufacturer publishes them. Measure the real ski.
2. **D3 widths** are photo-derived (±4 %). The photographed lengths are unknown, and proportional scaling with length is assumed (true for Radar, assumed for D3).
3. **NEO III vs ION 4 outline differences** ("wider front / narrower tail" vs "widest tail") are below the photo resolution. They are not shown in the measured table.
4. **ION 4 = ION III shape** is a D3 claim. All ION III shape descriptions (widest tail, shallowest tunnel, rocker) are assumed to carry over.
5. The **ION III "rocker moved to under the rear-foot toes"** statement comes from one dealer only.
6. **Radar 2026 vs 2027 widths:** dealer listings show the same max-width and area table for 2026 and 2027. Radar's CAD renders and dealer text say the 2027 forebody is ≈ 2.5 mm narrower. The 2026 table on dealer sites may have been copied from 2027.
7. **Radar 65" surface area** 344.841 in² (Radar) vs 344.05 in² (dealer). The dealer value fits the scaling of the other sizes, so Radar's figure is probably a typo.
8. **Radar speed band:** Radar says 32–36 mph; one dealer says 34–36 mph.
9. **NEO III 64":** listed on the product page but not in the current size chart.
10. **Rider and reviewer quotes from BallOfSpray** were read through search summaries (the site blocks automated fetching). Several refer to older model years (2018–2024 Vapor, ION 1–3, NEO 1–2). **No formal independent review of the NEO III, ION 4 or 2027 Vapor Pro Build was found**, and no WaterSki magazine test of these models.
11. **Which model each pro rides** is not verified. Only brand affiliation (2025 Pro Tour leaderboard, Radar team page) is confirmed.
12. **Fin outline shape** (only length, depth and DFT are published) and **rear-foot position** are estimates.
13. **Onside/offside sign mapping** for the IMU (left-foot-forward: right turns onside) should be checked against video before it is used in advice.
14. All of Section 7 (IMU tendencies and advice) is a **hypothesis**. The thresholds (for example 15–20 % asymmetry) are placeholders until real on-water data exist.
