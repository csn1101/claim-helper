# sample_letters_hard

Nine **fictional** letters designed to break assumptions, so that extractors can be compared fairly.

The first set (`sample_letters/`) was written together with the rule-based extractor, so it flatters
the rules. These letters use different wording, layouts, languages and traps. Each letter's
`testing_notes` in `answer_key.json` says what it tests.

Same rules as the first set: all names, numbers and companies are invented, the clause numbers are made up,
and no real person's letter belongs here. The answer key uses the same fields. A `null` in the key means
"the letter does not say", and an extractor should return `None` there instead of guessing.

Run:

    python -m app.evaluate --letters sample_letters_hard
    python -m app.evaluate --ai --letters sample_letters_hard
