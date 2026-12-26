# After-flight parts comparison

**Proposed pilot · One aircraft, one accessible zone, two inspections.** Start with an operator-approved training rig or retired aircraft. The first deliverable is a list of changes and evidence gaps that an inspector can verify. Keep the public demo on fictional records.

## 01 / Build the baseline at delivery

The question is “What belongs at this exact position on this aircraft today?” A factory photograph alone cannot answer it. Keep the factory record immutable and build a dated configuration from authorized installation, removal and modification events.

1. **Import the as-built record.** Obtain a serial-specific bill of materials, installation drawings, equipment list, approved alternatives and effectivity data under permission. Assign a stable aircraft ID, zone, assembly path, side, mounting position and slot. Give identical neighbors separate slots. Preserve quantities for non-serialized items.
2. **Capture before closure.** A technician records context views, close-ups, identifiers and evidence for concealed positions while accessible under the applicable procedure. Record camera calibration, scale target, viewpoint, date, operator and access state. Flag positions that require records, scheduled access or another inspection method.
3. **Reconcile.** Compare the imported list to build and acceptance records. A reviewer resolves duplicates, exceptions and unmatched positions. Keep unresolved items visible. Freeze a versioned factory snapshot with the evidence hashes and document revisions.
4. **Maintain the current state.** Apply authorized changes in effective-time order. Preserve the original baseline and every event. A pending or conflicting work order blocks automatic comparison at the affected positions. Freeze the expected configuration as of each flight.

## What counts as coverage?

| Position type | Baseline evidence | Post-flight evidence |
| --- | --- | --- |
| Visible, individually identified | Slot, label, serial, close-up | Same view plus a readable identifier |
| Repeated hardware | Pattern, count, anchor points | Registered pattern with each position visible |
| Concealed or inaccessible | Build record and authorized evidence | Record check or authorized access when applicable |
| Optional equipment | Applicable configuration and approved absence | Compare only when required for this aircraft |

**Scope boundary.** A walkaround cannot see through panels. Every required position stays in the inventory, including those a camera cannot assess. No flight clearance is issued.

---

# Rescan after a flight

**Start with the flight and the aircraft serial.** Verify the physical ID against the selected record, load its dated configuration and show a guided route. Keep the scan screen limited to the next view, coverage and retake prompts.

## 02 / Capture, align and compare

1. **Guide capture.** Take overlapping wide and close views using consistent landmarks. Detect blur, glare, occlusion, angle changes and missing scale. Ask for a retake before leaving the zone. Cache encrypted captures offline with a unique event ID and resume safely after reconnecting.
2. **Map every candidate to a position.** Register the scene to the baseline using multiple landmarks and camera pose. Add a multi-object detector and segmentation stage. Track objects across frames and enforce one-to-one slot assignments. Low registration quality or ambiguous left/right placement forces a rescan.
3. **Reconcile independent evidence.** Keep shape, tag, nameplate, serial, inventory and document findings separate. Require clear views of the mounting location before flagging possible absence. A missing detection alone goes to the evidence queue.
4. **Review exceptions.** Show before and after side by side with the slot highlighted, expected and observed values, source, reason and next action. Record the inspector’s disposition, supporting evidence and timestamp. A photo can open a discrepancy. Only an authorized record can change the expected configuration.

## Example review queue · fictional data

| Slot | Observation | Finding and next action |
| --- | --- | --- |
| L-07 | Mount visible and empty in two aligned views | Possible missing item. Request physical verification. |
| L-08 | Obstructed by a closed cover | Unobserved. Follow the applicable access procedure. |
| L-09 | Same family, different serial | Check removal and installation history. |
| L-10 | New serial with authorized work order | Show documented replacement and its effective date. |
| L-11 | Right-side item at left-side slot | Configuration conflict. Route to engineering. |

**Coverage example.** Of 50 expected positions, 40 were assessed visually, six checked only by record and four unresolved. Report 80% visual coverage. A finding can still be open on an assessed position.

---

# Check how parts fit together

**Separate identity, approved configuration and physical fit.** A family prediction helps find candidate records. It cannot establish installation eligibility, internal condition, torque, continuity or actual clearance.

## 03 / Run position and interface checks

| Check | Evidence required | When the check cannot pass |
| --- | --- | --- |
| Identity | Legible P/N and S/N where applicable, source and trace history | Unread, conflicting or duplicated identifiers go to review. |
| Applicability | Aircraft model, serial range, side, option, modification status, approved alternatives and effective date | Flag a documented exclusion. Missing or stale data stays unresolved. |
| Neighbor compatibility | Applicable revisions for the mating assembly, connector keying, electrical ratings, pressure class and required paired changes | Flag conflicts with a cited rule and identify both affected slots. |
| Physical fit | Approved tolerances, calibrated measurement, datum alignment and uncertainty | Escalate apparent interference or a gap. Request measurement if uncertainty overlaps a limit. |
| Service history | Applicable utilization, life limits, inspection status, change records and directive status | Refer overdue or indeterminate status to the authorized reviewer. |

## Example · a motor and its actuator

A motor looks correct and its P/N appears in a parts catalog. The aircraft’s configuration permits that motor only with actuator revision C. The installed actuator record shows revision B. Raise a **paired-component conflict** and display both records and the applicable source revision. If the actuator revision is unreadable, show **insufficient evidence**. Never substitute a seller’s listing for approved applicability data.

## Decision ownership

A capture service validates image quality. A vision service proposes positions and identities. A records service retrieves authorized revisions. A deterministic rules engine evaluates applicability and interfaces. A reviewer assembles the evidence and routes open questions to an inspector. Generated explanations cannot overwrite rules, dismiss discrepancies or authorize release.

**US reference points.** Verify the governing authority and operator program before field use. See [FAA AC 20-62E](https://www.faa.gov/regulations_policies/advisory_circulars/index.cfm/go/document.information/documentID/780198) for part identification and eligibility, [14 CFR 43.13](https://www.law.cornell.edu/cfr/text/14/43.13) for maintenance methods and [14 CFR 43.7](https://www.law.cornell.edu/cfr/text/14/43.7) for return-to-service authority.

---

# Delivery and validation

**First milestone.** Demonstrate a repeatable comparison on 30–50 known positions in one zone. Use a controlled fixture for seeded faults. Never remove or misfit hardware on an operational aircraft for testing.

## 04 / Build in four stages

| Stage | Deliverable | Exit check |
| --- | --- | --- |
| 1 · Records | Read-only import, versioned slot inventory, document index and role controls | Every pilot slot links to evidence or a recorded gap. |
| 2 · Capture | Guided photos, offline retry, registration, object tracks and coverage map | Replaying a scan creates no duplicates. Hidden items remain unresolved. |
| 3 · Differences | Before/after viewer, approved change history and paired-part rules | Each alert cites its position, evidence and rule revision. |
| 4 · Shadow trial | Independent inspectors grade predictions before seeing AI output | Review false negatives and workload with engineering before expanding. |

## Minimal data contract

- **Configuration** · aircraft serial, snapshot ID, effective time, previous version, work order and approval reference.
- **Position** · zone, assembly, slot, parent and mating slots, expected quantity, P/N, S/N, revision, alternatives, tolerances, access class and applicable source.
- **Observation** · flight ID, scan ID, slot, calibrated pose, visibility, candidate IDs, measurements and uncertainty, file hash, model version and timestamp.
- **Finding** · expected versus observed, status, reason, evidence links, rule revision, assigned reviewer, disposition and signed change reference.

## Test and protect the pilot

Include unchanged positions, known removals, authorized swaps, wrong sides, duplicate serials, incompatible neighbors, occlusion, glare, stale documents, offline replays and wrong-aircraft scans. Hold out complete airframes or sessions. Measure per-slot missed removals, wrong-slot assignments, false alarms per zone, coverage and review time. Report sample sizes and uncertainty. Pause expansion on any missed seeded critical case or false clearance. Agree acceptance thresholds with the operator before trials.

Use private storage, role-based access, encryption, immutable audit logs and an agreed retention policy. Read only licensed engineering sources. Keep exports separate from official systems until approved. US examples include [14 CFR 43.9](https://www.law.cornell.edu/cfr/text/14/43.9) and [14 CFR 91.417](https://www.law.cornell.edu/cfr/text/14/91.417) for applicable records.
