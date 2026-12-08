# Data assumptions

The [real dataset](../data/fall-2026.real.json) contains the extracted workbook records. The shared [scheduling assumptions](../data/scheduling-assumptions.json) supply the following experimental inputs separately. The original Excel file is the reference for what was published in Fall 2026.

| Area | Experimental setting |
| --- | --- |
| Room capacity and enrollment | **45 seats per room** and **45 students per workbook group**, including provisionally treating the Allied heading as one attendance resource. Each value is stored independently and marked `ASSUMED`. Synthetic enrollment sizes are specified separately and are at most 45. |
| Times and contact periods | Interpret the workbook's clock ranges as daytime local times (`11:30-2:25` means `11:30–14:25`). Period starts are an hour apart; single periods end after 55 minutes. Derive contact lengths from observed meetings. Credits are separate. The three projects have unknown requirements. |
| Teaching calendar | Use the 47 observed weekday/time periods as a provisional grid. Four Monday/Wednesday evening periods (17:30 and 18:30) are provisionally Allied-only. There are no approved slot rules or confirmed Friday prayer/CSP event windows in the supplied data. |
| Teacher availability | Default every workbook-derived scheduling profile to `ALL_PERMITTED_SLOTS` with `ASSUMED` provenance and an empty unavailable list. Keep preferences `null`. The course's resource label remains as assigned in the workbook. |
| Room availability | Apply the same assumed availability default separately for each room. All room exception lists are empty. A booking is evidence of use, so it does not determine availability in other periods. |

## Course component policy

Course components come from the workbook's source type column (`K`), not from credit hours. The real catalogue has 43 lecture-only codes, 20 lab-only codes, one code with both (`SEN 320`, a preserved source conflict), and two project-only codes. The 66 lecture offerings and 31 lab offerings are meeting-level records, not 97 unique course codes. A lecture-only course is never given a lab, a lab-only course is never given a lecture, and the three projects remain unresolved until their contact and room requirements are confirmed.

## Confirmed room policy

The project specification classifies all 16 workbook room codes: 10 lecture rooms and six general-purpose computer labs (`E-L`, `NW-L`, `PL1`, `PL2`, `SL1`, `SL2`). The `PL`, `SL`, and `NW` labels are descriptive. Any lab can serve any lab offering if it fits the group, is available for the full meeting, and has no overlap. Theory requires a lecture room. `B1` and `B2` are in the basement per the project specification; other locations and buildings are unset.

## Teacher identity handling

The workbook contains 47 exact resource strings and 46 labels after trimming. Each original entry remains traceable to an `E` cell. Eight pairs of labels are grouped **provisionally for double-booking checks**, using a stable `REAL-T…` profile ID anchored to a named workbook label. This produces **38 scheduling resources** from workbook labels. It is a conservative identity assumption that can impose extra conflicts if a pair represents two people. The roster has yet to confirm any of these eight pairs. `ODL/ Mr. Humaid Atif` remains one distinct resource with an unresolved composite label.

## Synthetic planning inputs

The extended dataset adds four fictional course groups, eight fictional instructor profiles, and 35 fictional course codes with one offering each. The instructor IDs contain no real names. Each has two hard unavailable slots and one soft slot to avoid so the experiment can exercise both availability and preference handling. The course plans use observed patterns: a two-credit lecture has one two-period meeting, a three-credit lecture has meetings of one and two periods, and each one-credit lab occupies one three-period block. They share the existing rooms and provisional calendar. See the [addition manifest](data_audit.md#synthetic-additions) for each record and its assignment.
