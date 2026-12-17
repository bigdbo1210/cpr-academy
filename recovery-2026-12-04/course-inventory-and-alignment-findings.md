# CPR Academy — Course Inventory and Alignment Findings

**Date:** December 4, 2026 (night)
**Prepared for:** Derrick Durand Dennis Sr. (owner) and Chad (independent QA)
**Type:** READ-ONLY findings. Nothing on the site, in the code, or in the catalog was modified to produce this document.
**Sources:** the catalog and course-flow code in `app.py` / `course_content.py` (commit 3535f00, the build live in production), the live site at https://cpr-academy.onrender.com (home catalog, course pages, and /policy, read December 4, 2026), the Phase 2 browser student-journey evidence (ENR-25E8FB), and the AHA policy sources cited in Section 3.

**The yardstick (owner's clarified operating model):** the Academy is a payment, registration, intake, and student-management platform. The student pays and registers on the site; the instructor purchases/assigns the official AHA course through Training Central and sends the AHA link through the dashboard; the student completes official AHA coursework; skills sessions happen in person when AHA requires them; the instructor verifies completion and facilitates the official AHA credential. **The Academy must not replace official AHA coursework, assessments, or certification issuance.** Any internal module set, quiz, or site-issued certificate that stands in for an AHA course, an AHA assessment, or an AHA credential is a conflict under this model.

---

## 1. How the site actually delivers courses today (mechanics, from the code)

- **13 courses** are in the catalog (`COURSES` in app.py). PEARS is not sold online and is not in the catalog.
- **11 of the 13 courses carry Academy-written internal content in the codebase** (module sets and question banks in `course_content.py`, plus the Shaken Baby set in `app.py`). Only ACLS and PALS carry none.
- The internal content is **actively served** (reachable through `/learn/<enrollment>` and `/quiz/<enrollment>`) for **9 courses**: Heartsaver CPR AED, Heartsaver Pediatric, Heartsaver First Aid CPR AED (Combined), Heartsaver First Aid, AED Training, Babysitters & Nanny, Shaken Baby Prevention, Heartsaver Bloodborne Pathogens, and the BLS Instructor Course.
- For BLS (Blended) and BLS Skills Check-Off, internal content exists in the code but the routes redirect away from it (BLS → official HeartCode at eLearning.heart.org; Skills → direct session booking). That content is **dormant**, not served.
- **Site-issued certificate mechanics:** for every actively served internal course, passing the internal quiz at 80%+ generates an Academy certificate code (`DBO-2026-…`). Once the enrollment reaches SKILLS_PASSED or COMPLETE, `/certificate/<code>` renders the Academy's own completion certificate (Don't Be Ordinary CPR branding, instructor signature line). For blended workflows the certificate template is rendered with AHA lines shown (`show_aha_lines` is true for every workflow except `online_only`).
- Only **two** courses are wired to the official AHA eCard pathway in code (`OFFICIAL_COURSES = {"bls", "bls-skills"}`): HeartCode access-code assignment, student upload of the AHA completion certificate, instructor verification, roster, eCard.
- The /policy page's AHA Course Disclosure states that "the BLS and Heartsaver courses" lead to the AHA eCard — a promise the internal-course flow for the Heartsaver line does not fulfill, because the coursework and assessment the student actually completes on the site are the Academy's, and the document the site itself issues is the Academy's certificate. The disclosure also omits ACLS and PALS from its eCard list even though their course pages promise AHA Provider eCards.

**Conflict count (summary):**

| Class | Courses | Count |
|---|---|---|
| **A — Academy coursework/assessment substituted for an AHA course whose page promises the official AHA eCard** | Heartsaver CPR AED, Heartsaver Pediatric, Heartsaver First Aid CPR AED (Combined), Heartsaver First Aid, Heartsaver Bloodborne Pathogens | 5 |
| **B — Academy coursework + site certificate substituted for an AHA pathway credential** | BLS Instructor Course | 1 |
| **C — Non-AHA Academy courses delivered as coursework on the platform (honest "not an AHA eCard" labeling, but the platform is acting as the school, which the model forbids)** | AED Training, Babysitters & Nanny, Shaken Baby Prevention | 3 |
| **D — Dormant internal content present in code, not reachable by students** | BLS (Blended), BLS Skills Check-Off | 2 |
| **E — No internal content; flow already follows the model** | ACLS, PALS | 2 |

**9 courses actively serve internal coursework that conflicts with the operating model; 6 of them (Classes A + B) substitute Academy coursework or an Academy certificate for an AHA course or AHA credential.**

---

## 2. Course-by-course inventory

### 2.1 BLS Provider (Blended) — $173 — Class D (dormant content; flow aligned)

- **Site description (summary):** AHA's own HeartCode BLS product wording (dramatizations, animations, interactive activities), plus a site framing sentence: the price includes the HeartCode BLS Online license, the BLS Provider Manual eBook, the hands-on skills session, and the AHA BLS Provider eCard.
- **Applicable AHA course:** HeartCode® BLS Online (the online portion of the AHA BLS Provider blended course).
- **Official AHA online coursework:** Yes — HeartCode BLS at eLearning.heart.org.
- **Skills requirement (AHA model):** Hands-on practice and skills testing with an AHA Instructor is required after the online portion.
- **Official credential:** AHA BLS Provider eCard, valid two years.
- **Internal content on the Academy:** 8 modules and 25 questions exist in `course_content.py` — but `/learn` and `/quiz` redirect `aha_blended` enrollments to My Courses with a message pointing to the official HeartCode course, so students never see them. The published "How it works" is the model flow: pay → HeartCode access code in My Courses → complete the AHA course → upload the AHA completion certificate → instructor verifies it through AHA's verification service → book skills session → eCard issued.
- **Conflicts:** None active. Residual risk: the dormant internal BLS course (a full substitute curriculum for the AHA's flagship course) sits one workflow-flag change away from being served. Inventory it for removal in the alignment plan.

### 2.2 BLS Skills Check-Off — $83 — Class D (dormant content; flow aligned)

- **Site description (summary):** The hands-on skills session for students who already completed HeartCode BLS Online elsewhere; quotes AHA's completion rule (online course + hands-on skills session both required for the AHA course completion eCard, valid two years). No license or eBook included.
- **Applicable AHA course:** Not a standalone AHA product — it is the hands-on portion of HeartCode BLS blended learning.
- **Official AHA online coursework:** The prerequisite HeartCode BLS Online, completed by the student before booking (verified from the student's uploaded AHA completion certificate).
- **Skills requirement:** This listing *is* the skills session.
- **Official credential:** AHA BLS Provider eCard, valid two years.
- **Internal content:** 2 modules and 10 questions exist in the code, but the course is flagged direct-booking: `/learn` redirects to the booking page ("This course has no online modules"). Not served.
- **Conflicts:** None active; dormant content as in 2.1. Wording note: "Check-Off" is a site label, not an AHA course name — acceptable, and the page ties it correctly to HeartCode completion.

### 2.3 ACLS (Blended) — $328 — Class E (aligned)

- **Site description (summary):** AHA's HeartCode ACLS product wording (personalized adaptive algorithm, self-directed content, probes, cognitive assessment activities), plus site framing: price includes the HeartCode ACLS Online license (Provider Manual eBook inside the course), the skills session, and the AHA ACLS Provider eCard.
- **Applicable AHA course:** HeartCode® ACLS Online (online portion of the AHA ACLS Provider blended course).
- **Official AHA online coursework:** Yes — HeartCode ACLS at eLearning.heart.org, assigned through Training Central (the site's "How it works" says exactly this).
- **Skills requirement (AHA model):** Hands-on skills session with an AHA Instructor required.
- **Official credential:** AHA ACLS Provider eCard, valid two years.
- **Internal content:** None — 0 modules, 0 questions. No Academy quiz, no Academy certificate path.
- **Conflicts:** None on content or credential. Two wording notes: (1) the /policy AHA disclosure omits ACLS (and PALS) from the list of courses that lead to an AHA eCard, contradicting this page's promise; (2) in code, `requires_skills()` returns False for the `aha_online` workflow — harmless today because there is no internal flow to gate, but the flag should not be relied on if ACLS pages are rebuilt.

### 2.4 PALS (Blended) — $328 — Class E (aligned)

- **Site description (summary):** AHA's HeartCode PALS product wording (adaptive algorithm, probes, cognitive assessment activities), plus site framing: price includes the HeartCode PALS Online license (Provider Manual eBook inside), the skills session, and the AHA PALS Provider eCard.
- **Applicable AHA course:** HeartCode® PALS Online (online portion of the AHA PALS Provider blended course).
- **Official AHA online coursework:** Yes — HeartCode PALS at eLearning.heart.org, assigned through Training Central.
- **Skills requirement (AHA model):** Hands-on skills session with an AHA Instructor required.
- **Official credential:** AHA PALS Provider eCard, valid two years.
- **Internal content:** None.
- **Conflicts:** None on content or credential. Same /policy disclosure omission as ACLS.

### 2.5 Heartsaver CPR AED (Blended) — $169 — Class A (substitution conflict)

- **Site description (summary):** AHA's Heartsaver® CPR AED Online product wording, plus site framing: price includes "the online course," the Heartsaver course eBook, the skills session, and the AHA eCard. The credential line promises "Your official American Heart Association Heartsaver eCard (valid two years), issued through the authorized AHA pathway."
- **Applicable AHA course:** Heartsaver® CPR AED Online (AHA's own online course) + hands-on skills session.
- **Official AHA online coursework:** Yes — AHA sells and delivers Heartsaver CPR AED Online itself; under the model the student takes *that* course, assigned through Training Central.
- **Skills requirement (AHA model):** Hands-on skills session required for the Heartsaver CPR AED eCard.
- **Official credential:** AHA Heartsaver CPR AED eCard, valid two years.
- **Internal content actually delivered:** **5 Academy modules and a 15-question Academy assessment** (80% to pass), followed by an Academy certificate code. The published "How it works" tells the student to "complete the online modules in order… and pass the 15-question assessment" — those are the Academy's modules, presented under a page that promises the official AHA online course and eCard.
- **Conflicts:** (1) Academy coursework and assessment substituted for AHA's own online course while the page promises the AHA pathway — the core model violation. (2) The Academy certificate generated for this enrollment renders with AHA lines shown, blurring which credential the student earned. (3) A student who completes only what this site serves has **not** completed AHA's Heartsaver CPR AED Online, so the promised eCard cannot properly issue from this flow.

### 2.6 Heartsaver Pediatric (Blended) — $169 — Class A (substitution conflict)

- **Site description (summary):** AHA's Heartsaver® Pediatric First Aid CPR AED Online product wording (childcare audience, illnesses and injuries in a child or infant), plus site framing: online course, eBook, skills session, and AHA eCard included.
- **Applicable AHA course:** Heartsaver® Pediatric First Aid CPR AED Online + hands-on skills session.
- **Official AHA online coursework:** Yes — AHA's own online course.
- **Skills requirement (AHA model):** Hands-on skills session required, including child and infant CPR.
- **Official credential:** AHA Heartsaver Pediatric First Aid CPR AED eCard, valid two years.
- **Internal content actually delivered:** **6 Academy modules and a 15-question Academy assessment**, Academy certificate code on pass.
- **Conflicts:** Same three as 2.5 — Academy coursework substituted for the AHA online course under an AHA-eCard promise; AHA-lined Academy certificate; the flow as served cannot itself support the promised eCard.

### 2.7 Heartsaver First Aid CPR AED (Blended) — $160 — Class A (substitution conflict)

- **Site description (summary):** Site-written summary ("The complete Heartsaver package in one course") rather than a single AHA product description, plus framing: online course, eBook, skills session, and AHA eCard included for one flat $160.
- **Applicable AHA course:** AHA's Heartsaver First Aid CPR AED (the combined Heartsaver course; online components are Heartsaver First Aid Online + Heartsaver CPR AED Online) + hands-on skills session.
- **Official AHA online coursework:** Yes — AHA's Heartsaver online courses.
- **Skills requirement (AHA model):** Hands-on skills session required.
- **Official credential:** AHA Heartsaver First Aid CPR AED eCard, valid two years.
- **Internal content actually delivered:** **10 Academy modules (the CPR AED set + the First Aid set) and a 30-question Academy assessment**, Academy certificate code on pass.
- **Conflicts:** Same three as 2.5. Additional note: this is the combined course the owner has priced as one flat $160 (never stacked) — the price is his and is not in question; the conflict is solely that Academy coursework stands in for the AHA coursework the price buys.

### 2.8 Heartsaver First Aid — $107 — Class A (worst conflict on the site)

- **Site description (summary):** AHA's Heartsaver® First Aid Online product wording; tag line "Online course — no hands-on skills session"; credential line promises "Your official American Heart Association Heartsaver First Aid eCard (valid two years), issued through the authorized AHA pathway once you complete the course requirements."
- **Applicable AHA course:** Heartsaver® First Aid Online — AHA's own self-directed online course.
- **Official AHA online coursework:** Yes — and under AHA's model this course is completed **entirely online**; no hands-on skills session is required for the Heartsaver First Aid eCard.
- **Skills requirement (AHA model):** None.
- **Official credential:** AHA Heartsaver First Aid eCard, valid two years.
- **Internal content actually delivered:** **5 Academy modules and a 15-question Academy assessment** — not AHA's online course. The Phase 2 browser journey (ENR-25E8FB, December 4) proved the live behavior end to end: the test student completed the Academy's modules, passed the Academy's quiz at 100%, and was then told the certificate waits on booking an **in-person hands-on skills session and instructor skills verification** — for a course whose page says there is no skills session and whose AHA counterpart requires none. Certificate code DBO-2026-F7B7EA was generated by the Academy, not issued by AHA.
- **Conflicts (three-way contradiction):** (1) Academy coursework/assessment substituted for AHA's online course while the page promises the AHA eCard. (2) The page promises "no hands-on skills session" and the /policy disclosure repeats that the First Aid eCard issues "once the online course requirements are complete, with no hands-on skills session" — but the post-quiz flow gates the document on an in-person skills session anyway. (3) The quiz page header says "Five questions… 4 of 5 to pass" while presenting 15 questions. This is the course a paying student is most likely to be misled by, and it is the one already exercised by a real (test) purchase.

### 2.9 AED Training — $104 — Class C (platform-as-school; labeling honest)

- **Site description (summary):** Site-written: "Focused AED training: how an AED works, pad placement, safety, special situations, and confident, fast response when someone collapses." Credential line is explicit and honest: "A Don't Be Ordinary CPR, AED & First Aid Training, LLC online course-completion certificate with a unique verification code. **This is not an AHA eCard.**"
- **Applicable AHA course:** None. AHA has no standalone AED course; AED skills are a component of Heartsaver CPR AED / BLS.
- **Official AHA online coursework:** None exists for a standalone AED course.
- **Skills requirement (AHA model):** N/A — no AHA credential. (AED psychomotor skill is normally hands-on; the site course is online-only, which the page states.)
- **Official credential:** None. Academy completion certificate only, honestly labeled.
- **Internal content actually delivered:** 4 Academy modules and a 10-question Academy assessment; Academy certificate issued here on pass.
- **Conflicts:** No AHA-credential confusion — the labeling is the most honest on the site. The conflict is with the operating model itself: the Academy is delivering coursework, an assessment, and a completion document, i.e., acting as the school. Under the owner's model this course either becomes an AHA course sold through the intake flow (Heartsaver CPR AED covers AED) or it cannot be delivered as Academy coursework. Owner decision required; no deception issue in the meantime.

### 2.10 Babysitters & Nanny (Blended) — $166 — Class C (platform-as-school)

- **Site description (summary):** Site-written: "Safety, first aid, and emergency confidence for the people families trust with their children." No AHA credential line on the listing; the workflow's default credential text is the Academy certificate ("issued after your instructor verifies your hands-on skills in person. This is not an AHA eCard").
- **Applicable AHA course:** None. AHA offers no babysitter course; the nearest AHA product is Heartsaver Pediatric First Aid CPR AED.
- **Official AHA online coursework:** None for this course.
- **Skills requirement (AHA model):** N/A. The site adds its own "hands-on skills session for practice and review" step.
- **Official credential:** None. Academy certificate, issued on the site after the session is verified.
- **Internal content actually delivered:** 6 Academy modules and a 15-question Academy assessment.
- **Conflicts:** Platform-as-school conflict as in 2.9, with one added presentation risk: the "(Blended)" format label and skills-session step mirror the AHA blended pathway's shape, which can lead a buyer to assume an AHA-backed credential even though the fine print says otherwise. If this offering continues at all under the model, the natural AHA-aligned form is Heartsaver Pediatric sold through the intake flow.

### 2.11 Shaken Baby Prevention — $99 — Class C (platform-as-school; labeling honest)

- **Site description (summary):** Site-written: "Recognize, prevent, and respond to abusive head trauma — required knowledge for childcare professionals, foster and kinship caregivers, and parents." Online-only.
- **Applicable AHA course:** None. AHA offers no abusive-head-trauma course.
- **Official AHA online coursework:** None.
- **Skills requirement:** None (knowledge course).
- **Official credential:** None. Academy completion certificate with verification code, honestly labeled "This is not an AHA eCard."
- **Internal content actually delivered:** 3 Academy modules and a 10-question Academy assessment, written for this course specifically; certificate issued immediately on pass.
- **Conflicts:** Platform-as-school only. No AHA name, course, or credential is invoked. Owner decision (same fork as 2.9): the model as clarified does not leave room for Academy-delivered coursework, however honestly labeled.

### 2.12 Heartsaver Bloodborne Pathogens — $93 — Class A (substitution conflict under an AHA name)

- **Site description (summary):** AHA's own Heartsaver® Bloodborne Pathogens product wording, including AHA's framing that the course "is designed to meet Occupational Safety and Health Administration (OSHA) requirements for bloodborne pathogens training when paired with site-specific instruction," the Protect/Act/Clean/Tell lesson structure, and the annual-retake requirement.
- **Applicable AHA course:** Heartsaver® Bloodborne Pathogens (AHA's own online course).
- **Official AHA online coursework:** Yes — AHA delivers this course online itself.
- **Skills requirement (AHA model):** None — online course. (OSHA compliance additionally requires the employer's site-specific instruction, which the site's prerequisites state correctly.)
- **Official credential:** AHA Heartsaver Bloodborne Pathogens course completion eCard (participation credential), valid one year (annual training requirement).
- **Internal content actually delivered:** **4 Academy modules and a 10-question Academy assessment**, and the credential the site issues is the Academy's own online completion certificate (the `online_only` credential text: a Don't Be Ordinary certificate, "not an AHA eCard").
- **Conflicts:** The course is sold under AHA's trademarked course name with AHA's own description text, but the coursework delivered is the Academy's and the document issued is the Academy's — the reverse of the disclosure a buyer would expect from the name and description. Substitution conflict (Class A) plus the trademark/verbatim exposure covered in Section 3. This is the second-worst conflict on the site after First Aid (2.8).

### 2.13 BLS Instructor Course (Blended) — $619 — Class B (pathway substitution)

- **Site description (summary):** Site-written: "This is the American Heart Association BLS Instructor pathway — BLS Instructor Essentials, coaching practice, and monitored teaching… The $619 price includes the printed BLS Instructor manual."
- **Applicable AHA course/pathway:** AHA BLS Instructor pathway: current BLS Provider certification → BLS Instructor Essentials (AHA's online course) → instructor-led instructor course → monitored teaching, all through an aligned Training Center → AHA BLS Instructor eCard.
- **Official AHA online coursework:** Yes — BLS Instructor Essentials is AHA's online course.
- **Skills requirement (AHA model):** In-person instructor course and monitored teaching through the Training Center are mandatory; an instructor credential cannot issue from a website flow.
- **Official credential:** AHA BLS Instructor eCard, issued through the Training Center/Atlas.
- **Internal content actually delivered:** **5 Academy modules and a 15-question Academy assessment**, then an in-person instructor session booking, then — per the site's own "How it works" — "your certificate is issued here," i.e., an Academy certificate standing where the AHA Instructor eCard process belongs.
- **Conflicts:** (1) Academy coursework substituted for AHA's Instructor Essentials online course. (2) A site-issued certificate presented as the outcome of the AHA instructor pathway; instructor status is conferred through the Training Center alignment and Atlas, not by this platform. (3) The prerequisite line ("instructor pathway approval required") gestures at the TC gate but the flow itself does not enforce or document it.

---

## 3. AHA verbatim permission research

**Question:** May an authorized AHA instructor / Training Center reproduce official AHA course descriptions **verbatim** on his own commercial website — and under what conditions?

**Bottom line: No published AHA policy grants that right, and AHA's published copyright policy points the other way.** AHA's copyright framework requires **prior written permission** for reproduction of AHA material; its standard permission criteria **exclude commercial/for-profit use** and carve ECC materials out of the standard allowance entirely; and its permission guidelines state that permission will **not** be granted to duplicate material from an AHA website to another site, to use AHA service marks, or to use AHA materials to endorse a product, company, or service. Nothing in the Program Administration Manual creates an exception that licenses Training Centers or instructors to copy ShopCPR/eLearning course descriptions onto their own sites. The genuinely ambiguous zone is narrow — short, factual product descriptions are widely reproduced by real Training Center websites in practice, and AHA's own course-finder ecosystem expects TCs to market AHA courses — but practice is not a written grant, and the US PAM (the edition that governs a US instructor) sits behind the Atlas/Instructor Network login and could not be read for this report. **Treat verbatim reproduction as not permitted until AHA says otherwise in writing.** The authoritative channels are named at the end of this section.

### What the sources say

1. **AHA owns the copyright and requires prior written consent.** The Program Administration Manual (2026 International edition, "Copyright of AHA Materials," p. 24 — the US edition carries the same policy family and the US PAM is the governing document for this business): "The AHA owns the copyrights of AHA textbooks, manuals, and other ECC training materials. These materials may not be copied, in whole or in part, without the prior written consent of the AHA." Permission requests go through AHA's copyright channel.
   Source: https://irishheart.ie/wp-content/uploads/2026/02/Program-Administration-Manual-PAM-International-Version-2026-English.pdf
2. **AHA's course FAQs say the same to instructors directly:** "The AHA owns the copyrights to AHA textbooks, manuals and other CPR, first aid, and advanced cardiovascular care training materials. These materials may not be copied, in whole or in part, without the prior written consent of the AHA. To request permission to reprint, copy or use portions of … materials, submit a written request to the AHA at copyright.heart.org."
   Source: https://cpr.heart.org/en/resources/faqs/course-faqs
3. **AHA's Copyright Permission Guidelines** — the operative permission regime. Standard grants require that the material be reproduced **for educational purposes** and **"will not be used for a commercial or for-profit activity or to promote a commercial product,"** with the AHA copyright statement included; the 10%-of-text allowance expressly **does not apply to ECC materials**. "Permission will not be granted to: use any AHA service marks (including the AHA and ASA logos)…; **use AHA materials to endorse (implied or otherwise) a product, company or service**; copy an entire publication…" A commercial course-sales page fails the non-commercial criterion on its face, and copying web copy from ShopCPR to the Academy site is the "duplicate material from the AHA website to another site" pattern AHA's legal-position page lists as not grantable.
   Sources: https://u1-cd-heart.sc.heart.org/en/about-us/statements-and-policies/copyright-permission-guidelines and https://www.heart.org/en/about-us/statements-and-policies/aha-legal-position
4. **Trademarks and advertising (PAM, "Trademarks" and "Using AHA Verbiage, Logos, and Marks," pp. 44–45).** The AHA stylized name and heart-and-torch logo "are trademarks of the AHA… Only the AHA may use these trademarks"; they "may not appear in advertising or announcements for AHA courses… unless specifically authorized by the AHA." No Training Center may use any other AHA trademarks "without a separate written license." Advertising **may** state that a specific course is an AHA course if AHA course criteria are met, but may not imply AHA sponsors, owns, or manages the business; instructors may not use their AHA Instructor title on business cards or other advertising materials; the PAM gives approved phrasings (e.g., "Instructor authorized to teach American Heart Association courses"). The ITC Seal is a separate, application-gated mark available to Training Centers only, under its own guidelines — it is not available to an individual instructor or Training Site. AHA course names (Heartsaver®, HeartCode®) are AHA marks; nominative use to identify the genuine course being sold is the normal, expected pattern across the Training Network, but logo artwork and eCard imagery are not licensed by that practice.
   Source: https://irishheart.ie/wp-content/uploads/2026/02/Program-Administration-Manual-PAM-International-Version-2026-English.pdf
5. **A condition that DOES apply and is already met:** the PAM requires the AHA course fee disclaimer to be printed on all promotional materials, including websites, for courses where fees are charged. The Academy already carries it verbatim on /policy and on AHA-course pages (verified live, December 4, 2026).
   Source: PAM "Course Fees, Materials, and Equipment" (same PDF above); the disclaimer text as carried on the live site matches the PAM wording.
6. **Why this is not academic for this business:** the PAM's instructor-revocation list includes "**producing or issuing non-AHA course completion cards**" and "using non-AHA exams" (PAM, "Reasons for Instructor Revocation," p. 27). The Class A/B conflicts in Section 2 sit directly on that line, independent of the copyright question.
   Source: same PAM PDF.

### What is NOT permitted (on the published record)

- AHA and ASA **logos** and the heart-and-torch mark on the Academy site, cards, or ads (absent specific written authorization / a separate written license).
- **Course materials** in any form: manual/workbook content, course videos, exams and answer keys (AHA exams additionally may never be posted on a website or altered), algorithms and illustrations.
- **eCard imagery** — images of AHA eCards are AHA-published material/marks; nothing in the published policies licenses reproducing them as site decoration or proof.
- Using AHA material in a way that **endorses or implies endorsement** of the business, or phrasing that claims the business or its people are "AHA-certified / AHA-approved" (AHA's fraud-warning position; also reflected in the site's own November 2, 2026 language audit).
- Treating the **ITC Seal** as available: it is gated to Training Centers with an approved application.

### The ambiguity, stated plainly

Short ShopCPR product descriptions ("HeartCode BLS Online is the online portion of BLS blended learning…") are reproduced verbatim on a large number of real Training Center and instructor websites today — including, currently, this one (see the project's `aha-wording-sources-2026-11-15.md`, which documents that the live blurbs for the AHA courses were taken from AHA's ShopCPR pages verbatim or near-verbatim). Widespread practice may reflect tacit tolerance for factual course identification; it is not a published license, and AHA's written policy reserves the opposite position. Whether AHA Copyright Permissions would grant a written license for commercial course-page use, or confirm a nominative-use safe harbor for short descriptions, cannot be settled from public sources.

**Authoritative channels to ask (in order):** (1) **AHA Copyright Permissions** — written request via copyright.heart.org / the Copyright Permission Guidelines form, identifying the exact descriptions and the exact commercial use; (2) **the owner's aligned Training Center** — the TC is the instructor's principal resource for AHA policy questions and is itself responsible for its network's compliance; (3) **AHA ECC Customer Support / Atlas support** for Training Network policy confirmation. A short written answer from channel (1) or (2) settles what no amount of web research can.

---

## 4. Proposed alignment plan — FOR OWNER + QA APPROVAL (proposal only; nothing here is authorized or executed)

**Phase 0 — Decisions before any build (owner + QA).**
1. Owner rules on the Class C fork: AED Training, Babysitters & Nanny, and Shaken Baby Prevention cannot be delivered as Academy coursework under the clarified model. Options per course: (a) retire the listing; (b) convert the listing to the nearest genuine AHA course sold through the intake flow (Babysitters → Heartsaver Pediatric; AED Training → Heartsaver CPR AED); (c) keep as non-course services only if QA accepts a written exception to the model. No default is assumed.
2. Owner/QA note the dependency: **verbatim AHA descriptions are on hold** pending the Section 3 permission answer. Interim copy standard (Phase 1) is own-words factual descriptions + a link to the official AHA course page.
3. Email-and-password student authentication proceeds only as its own separately approved implementation (per QA direction §4), sequenced independently of this plan; nothing in this plan depends on it except the dashboard work in Phase 2, which should land after or alongside it.

**Phase 1 — Stop the substitution (content takedown, no new features).**
4. Take the internal module/quiz flow **offline for the five Class A courses and the Instructor course**: enrollment for those courses stops routing to `/learn` and `/quiz`; course pages stop describing Academy modules as the course. Interim course-page copy: own-words description of the genuine AHA course, what the price includes (AHA online license, skills session where required, eCard), and the model "How it works" (pay → instructor assigns the AHA course through Training Central → AHA link sent through the dashboard → complete AHA coursework → skills session if required → eCard).
5. Correct the three factual contradictions regardless of any other decision: First Aid's "no skills session" promise vs. the skills-gated certificate; the quiz header's "Five questions" text; the /policy disclosure's omission of ACLS/PALS from the eCard list.
6. Freeze the site-issued certificate for AHA-named courses: no Academy certificate (with or without AHA lines) should be generatable for Heartsaver, Bloodborne Pathogens, or Instructor enrollments. The Academy certificate survives, if at all, only for courses the owner expressly keeps under a Phase 0 exception — and never with AHA lines.
7. Remove or quarantine the dormant BLS / BLS Skills internal content (Class D) so it cannot be reactivated by a flag change.

**Phase 2 — Build the intake dashboard the model describes.**
8. Instructor dashboard gains the missing step of the model workflow: for each paid enrollment, a "send AHA access" action — the instructor records the Training Central assignment (course, assignment/link or access instructions, date sent) and the student sees it in My Courses with the official eLearning.heart.org destination. Enrollment states extend the existing ones (PAID → AHA ASSIGNED → AHA COURSE COMPLETE (certificate uploaded/verified) → SKILLS BOOKED → SKILLS PASSED → ECARD ISSUED), reusing the BLS pathway machinery that already works (license assignment, completion-certificate upload, instructor verification) and generalizing it beyond `OFFICIAL_COURSES = {bls, bls-skills}` to every AHA course sold.
9. Student-facing pages drop all Academy coursework UI (modules, progress, quizzes) for AHA courses; My Courses shows payment status, the AHA link/instructions once sent, the completion-certificate upload, and skills booking — the four things the model actually needs from the student.
10. Catalog copy pass, gated on the Section 3 outcome: if written permission (or a TC-confirmed safe harbor) arrives, restore AHA descriptions verbatim with whatever attribution AHA requires; if not, keep own-words descriptions with links to AHA's pages. Either way: no AHA logos, no eCard imagery, fee disclaimer retained, approved instructor phrasing only.

**Phase 3 — Verification (QA).**
11. Re-run the Phase 2 acceptance battery against the reshaped flows (successful payment → assignment → link delivery; failed/canceled checkout; duplicate submission; reconcile; persistence), plus a content audit confirming no internal module, quiz, or Academy certificate remains reachable for any AHA course.
12. Production (live-mode) approval remains QA's and the owner's, separately and explicitly, after Phase 3 evidence — it is not implied by any phase of this plan.

**Dependencies summary:** Phase 1 copy depends on nothing external and can be approved on its own. Phase 2 dashboard work depends on Phase 0 decisions (which courses survive) and should be sequenced with the separately approved email+password authentication implementation. Phase 1 step 4's *final* copy and all of step 10 depend on the AHA permission answer from Section 3. No step in this plan deletes catalog data or student records; takedown means routing and presentation changes, with existing enrollments preserved.

---

*End of findings. Prepared read-only; the site, code, and catalog were not modified.*
