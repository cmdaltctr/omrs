# benchmark-blind-audit-scoring Specification

## Purpose

Defines the mathematical bounds for blind unjudged-hit relevance bias audits and the consistent handling of empty or whitespace-only answers across Ragas judging, score joining, and claim verification.

## Requirements

### Requirement: Blind audit adjusted nDCG@10 uses exact expected binary normalisation

When estimating unjudged-hit bias for a question, the blind relevance audit SHALL model each arm-exclusive unjudged unit in that question's top-3 audit frame as independently relevant with probability equal to its arm's audited relevance share. The adjusted nDCG@10 of every setup on that question SHALL equal the exact expected binary nDCG@10 under that shared query-level relevance distribution.

#### Scenario: Single-gold question stays bounded and avoids bias inflation

- **WHEN** a question has 1 known gold unit, an ON setup ranks the gold unit at rank 1 and an arm-exclusive unjudged unit at rank 2, an OFF setup ranks the gold unit at rank 1 with no arm-exclusive unjudged unit, and the ON arm audited share is 0.5
- **THEN** the adjusted nDCG@10 of ON MUST equal 1.0, the adjusted nDCG@10 of OFF MUST equal 0.80657 to 5 decimal places, and the bias MUST equal +0.19343 rather than exceeding 1.0

#### Scenario: Adjusted nDCG@10 never exceeds 1.0

- **WHEN** any setup has any combination of known gold units and arm-exclusive unjudged units at ranks 1 to 3 with audited shares in [0.0, 1.0]
- **THEN** the adjusted nDCG@10 MUST lie within [0.0, 1.0]

#### Scenario: Additional relevant hit never penalises a setup

- **WHEN** a setup retrieves an arm-exclusive unjudged unit at rank 3 with positive audited share and another setup on the same question retrieves none while matching on known gold ranks
- **THEN** the setup with the rank-3 hit MUST score strictly higher adjusted nDCG@10 than the setup without it

#### Scenario: Saturated gold count and zero shares reduce to reported nDCG@10

- **WHEN** a question has 10 or more known gold units, or both arm audited shares equal 0.0
- **THEN** with zero shares the adjusted nDCG@10 MUST equal the reported nDCG@10, and with 10 or more gold units the denominator MUST equal the 10-rank ideal DCG

#### Scenario: Preregistration matches the audit formula

- **WHEN** the blind relevance audit specification in `preregistration.md` is compared against the audit scorer
- **THEN** `preregistration.md` MUST define the exact expected binary nDCG@10 query-level model rather than holding IDCG unchanged

### Requirement: Empty and whitespace-only answers are skipped consistently without paid judging

An answer whose text is missing, empty, or contains only whitespace SHALL NOT trigger paid Ragas judge calls or local claim judge calls. The Ragas stage SHALL still record a final `not_judged` row so row counts stay aligned, and score joining SHALL score the answer as 0.0 for correctness without flagging it as unjudged or undefined.

#### Scenario: Returned empty answer skips paid Ragas calls

- **WHEN** an answer row holds an empty string `""` after an empty-reply model error
- **THEN** the Ragas stage MUST send zero paid judge calls for that question and MUST write a final row marked `not_judged`

#### Scenario: Whitespace-only answer is treated identically across stages

- **WHEN** a closed-book or main answer row holds only whitespace such as `"   \n"`
- **THEN** the Ragas stage MUST skip judging it, the claim judges MUST skip it, and score joining MUST assign correctness 0.0 without marking it unjudged

#### Scenario: Correctness agreement gate does not inherit a discarded empty-answer score

- **WHEN** the correctness gate reads Ragas outputs for a run containing an empty answer
- **THEN** the empty answer MUST have no numeric Ragas score in the saved Ragas file and MUST be treated as unscored rather than contributing a discarded score

### Requirement: Legacy claim-kind stage entrypoint is absent

The claim-kind classification module SHALL expose only shared parsing, prompt, and alignment helpers and SHALL NOT retain an unused legacy stage function that drops uncited prose segments.

#### Scenario: Active claim-kind stage is the sole stage entrypoint

- **WHEN** the experiment harness or test suite invokes claim-kind stage execution
- **THEN** only the active stage implementation that classifies both cited claims and uncited prose segments MUST exist
