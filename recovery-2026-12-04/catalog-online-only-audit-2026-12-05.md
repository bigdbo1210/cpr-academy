# Online-Only Catalog Audit — December 5, 2026

Derrick's direction (Dec 5, 2026): for each course offered on the online Academy, use the official AHA description, and make sure there are **no in-person / instructor-led offerings on the online site**. Standing exception (Dec 4, 2026): nothing is in person except the hands-on skills session.

Audit of the live catalog in app.py (COURSES, HOW_IT_WORKS, templates) against that direction:

## Findings

1. **BLS Instructor Course — $619 — VIOLATION.** Its tag reads "Blended learning — BLS Instructor Essentials online portion + **in-person instructor session**," and its How It Works says: "Book your **in-person instructor session**, which includes coaching practice and monitored teaching." This is an in-person instructor-led offering sold on the online site. **Recommendation: remove it from the online catalog** (the instructor pathway can be handled through the in-person business, dontbeordinarycpr.com). Awaiting Derrick's ruling.
2. **Homepage copy — VIOLATION.** The online site's homepage headline is "Learn Online. Practice In Person." and its hours block advertises "**Hands-on skills sessions and instructor-led classes**" with the full class-hours table. Instructor-led classes belong to the in-person side of the business, not the online Academy. **Recommendation: rewrite the homepage block under Priority 4** so the online site speaks only to online courses + the skills-session exception.
3. **BLS Skills Check-Off — $83 — WITHIN THE EXCEPTION.** It is in-person by nature, but it *is* the hands-on skills session — the one in-person element Derrick allows. Its listing already says no online license and no eBook are included. Keep, subject to Derrick's confirmation.
4. **Blended AHA courses (BLS, ACLS, PALS, Heartsaver CPR AED, Pediatric, First Aid CPR AED)** — online course + included hands-on skills session. Within the exception. Their "How It Works" for the Heartsaver trio and Babysitters still describes Academy-built modules and Academy quizzes ("Complete the online modules in order… pass the 15-question assessment") — under the Training Central model those flows come out and each listing becomes AHA description + price + payment, with the course delivered through AHA Training Central. Already inventoried in course-inventory-and-alignment-findings.md; executed under Priority 4.
5. **Academy-content courses (AED Training, Shaken Baby Prevention)** — online-only, no in-person element; they carry Academy certificates (disclosed as not AHA eCards). No violation of the in-person rule; their place in the Training Central model is a Priority 4 decision for Derrick.
6. **Heartsaver Bloodborne Pathogens** — online-only, AHA-named; no in-person element. Priority 4 alignment item (see inventory findings).
7. **Dormant code copy:** an unused "instructor_led" workflow/credential text in app.py describes "the complete instructor-led course, written examination, and skills testing," and a template references a 'bls-instructor-led' course ID that is not in the catalog. Dead copy — remove in the Priority 4 cleanup so no instructor-led offering can surface.

## Status

Audit only — **nothing in the catalog or homepage was changed.** Changes execute under Priority 4 (Business Model Alignment) after Priority 1 closes, with Derrick's ruling on items 1–3 and his AHA descriptions pasted from his instructor account.
