"""Instructions and field examples for the two staffing drafts."""

MEASUREMENTS = """
## Evidence
For each line, copy a contiguous source_quote from the current user message in
its original language. Include the task, staffing and scheduling words together.
Every measurement and date must cite its own short, verbatim quote inside that span.
Reference data, the contract and other phases cannot supply missing facts.
Use only listed region codes. Remote means other staffing regions are explicitly OK.

## Calendar
Distinguish four meanings, even if they occur in one sentence.
- A calendar date gives month, day and year as stated. Keep an approximate month
  with day=null. Ordering alone or an ambiguous numeric date gives no exact date.
  For every exact day copy its numeral, ordinal or words to day_quote.
  Leave day_quote null only when no day is given. For a shared month use it
  for both dates but copy each endpoint literally, without repeating missing words.
  Copy an explicit year or year phrase to year_quote. Use an integer for a stated
  year and previous/current/next for relative years. Omitted years and quotes are null.
- A named day relative to today uses an anchor. Reserve next_workweek for the
  following week relative to today. A week identified by its starting date is
  one week of work. Supply its start and duration, omit the end. Cite the unit.
- A count from today until a date always uses after_today, even when written in
  words. Keep this wait separate from the task length. The anchor today means
  immediate, with no delay.
- A duration is the total length of a task. Quote the count AND its unit together.
  A single calendar unit counts as one even when the number is implicit.
  Keep the original days, weeks or months. Preserve the entire quantity, including
  any fractional part as a decimal. Use amount=null for vague or mixed-unit spans.
  Never round, convert units or compute dates.

## Allocation per person
Keep effort separate from dates, task length and headcount. Quote just the rate
and its work unit. A weekly rate describes effort, never task length.
- For a single session its length in hours or minutes is effort. A session
  named as a half or full day uses half_day or full_day with amount null.
  A range of possible rates is uncertain. Never pick one alternative.
- Use fte for a share of working time. For a fraction in words or digits extract
  its two integers and cite the words for time or capacity in basis_quote.
  Never divide. Use a numeric amount for a stated decimal FTE.
- Keep percent, days_per_week, half_days_per_week and hours_per_week in the
  stated unit. Use decimal amounts for mixed numbers. For a single session
  that combines hours and minutes, use total minutes and quote the whole time.
- Named full_time, half_time and unquantified part_time have amount null.
  Never assume part time means half time.
  Headcount and calendar length alone give effort=null, even for an entire phase.

## Examples of individual fields
Calendar targets
- "du 3 au 20 mai 2028" -> {"start_date":{"quote":"3","month":5,"day_quote":"3",
  "day":3,"year":null,"year_quote":null},"end_date":{"quote":"20 mai 2028",
  "month":5,"day_quote":"20","day":20,"year":2028,"year_quote":"2028"}}
- "early June next year" -> {"quote":"early June next year","month":6,"day_quote":null,
  "day":null,"year":"next","year_quote":"next year"}
- "le onze septembre" -> {"quote":"le onze septembre","month":9,"day_quote":"onze",
  "day":11,"year":null,"year_quote":null}
- "el próximo sábado" -> {"quote":"el próximo sábado","anchor":"next_saturday"}
- "dans onze jours" -> {"after_today":{"quote":"onze jours","amount":11,"unit":"days"}}

Measurements
- "trois quarts de son temps" -> {"effort":{"quote":"trois quarts de son temps",
  "unit":"fte","amount":{"numerator":3,"denominator":4,"basis_quote":"temps"}}}
- "2/3 FTE" -> {"effort":{"quote":"2/3 FTE","unit":"fte",
  "amount":{"numerator":2,"denominator":3,"basis_quote":"FTE"}}}
- "0.6 FTE for five months" -> {"effort":{"quote":"0.6 FTE","unit":"fte","amount":0.6},
  "duration":{"quote":"five months","amount":5,"unit":"months"}}
- "un jour par semaine pendant sept semaines" -> {"effort":{"quote":"un jour par semaine",
  "unit":"days_per_week","amount":1},"duration":{"quote":"sept semaines","amount":7,"unit":"weeks"}}
- "a 75-minute briefing next Friday" ->
  {"effort":{"quote":"75-minute","unit":"minutes","amount":75},"duration":null,
   "start_date":{"quote":"next Friday","anchor":"next_friday"},
   "end_date":{"quote":"next Friday","anchor":"next_friday"}}
"""

ANALYZE = (
    """## Staffing needs
Read raw_text. Give a short English project title and one line per distinct
staffing need, in order. Separate phases with different staffing or dates.
Return no lines without a staffing request. For a missing, conflicting or
ambiguous field use null. Keep the other facts. A singular request for someone
means one person. Leave genuinely unspecified headcounts null. For an undecided
rate keep one need with effort=null, even if the alternatives are precise.

## Schedule
Copy each stated fact, including a duration even alongside an explicit range.
If only a start and length are given, leave the end null. If only a range
is given, leave duration null. A named next weekday specifies an exact day.
For a single event on a known day, repeat it in BOTH dates, even for an anchor.
Work covering all of next week uses next_workweek for both boundaries. An event
with no specified day within a week keeps its effort and leaves both dates null.

## Location and skills
Carry the shared project region across phases unless another is stated. Copy
the location from raw_text into location_quote. A customer name is not a location.
Without evidence leave both location_quote and region_code null. NA means North
America. Default remote_ok to false.
Start source_quote at the beginning of the task clause, including a task
before the headcount. Keep the introductory words before any comma.
Map each task to the most specific catalog skill. Copy the full supporting clause
into context_quote, then the short original phrase into matched_from. Preserve
inflections, articles and attached prepositions. Gathering requirements and
framing use cases are discovery. Keep delivery skills off discovery unless
explicitly requested. Do not infer language or industry from location or
input language. A language skill needs an explicit proficiency request. Quote the
language separately. Preferences use required=false. Levels are 1 working
(default), 2 advanced (also experienced or senior), 3 expert (also "an expert in X" or
"X experts").
"""
    + MEASUREMENTS
)

CHANGE = (
    """## Changes to the current plan
Read change in full. Resolve each target by meaning across languages. Use one
edit per affected line_id. Scoping and discovery are preparation. Delivery and
implementation refer to the main work. Treat each named line as a period.
Limiting a move to one phase selects WHICH line moves. Both of its dates
move together unless the user specifically mentions a boundary or a new length.
Read through the last sentence before picking IDs. First exclude every phase
the user wants to preserve. Only edit a line when the user asks for a change
to it or to the whole plan. Use the same source_quote on multiple lines only
when the instruction applies to all of them.
Keep untouched fields null. Preserve all requested changes together. For a new
total use headcount and for additions or removals use headcount_delta.
Use effort only for an explicit new rate per person. For an approximate month
keep the month with day=null.

## Can every requested change be proposed?
First check ALL requested values, including staffing. A null field means the
user wants to keep it. If even one requested value is undecided, conflicting or
ambiguous, return {"edits":[]} for the whole message. This includes alternative
lengths, an unspecified rate and a single session without a specific day.
Example: "Three designers, either 40 or 70 percent" -> {"edits":[]}

## Example of selecting a line
Given 17 = training and 25 = rollout, "Ajoute un formateur.
On garde le déploiement tel quel." ->
{"edits":[{"line_id":17,"source_quote":"Ajoute un formateur.",
 "dates":null,"effort":null,"headcount":null,"headcount_delta":1,
 "region_code":null,"remote_ok":null}]}

## Schedule operation per line
Check the full date, including year modifiers anywhere in the instruction.
A new year alone changes the schedule even when the month and day match.
Use dates=null only for no schedule change. Choose one shape per phase.
1. To keep the duration, always use action and target. Use this same
   shape for a shift or a single boundary change.
   - move_keep_duration moves a phase by an offset or TO a date. The date
     is the new START by default. A phase name identifies a period of work,
     even if it sounds like a milestone. Keep staffing edits alongside the move.
   - end_only sets a new finish, last day or deadline, or extends or shortens
     BY an amount. The start stays. A phase name alone cannot mean its end.
   - finish_keep_duration also moves the start. Use it only when the text
     itself asks to keep the length along with the new finish.
   - start_keep_end requires a fixed deadline for THIS phase.
2. Two new boundaries use start_date and end_date. For all of next week
   use next_workweek for both. Never copy old dates to keep the length.
3. Only a NEW quantified length uses total_duration, including a short booking
   on a named day. Supply the entire new count and unit, never an increment.
   Include start_date if given (null keeps the old start). A workweek with a
   specified start date counts as a new length of one week.
For a target date use the stated calendar reference. For a shift from a stored
date use a positive amount in the original unit with direction. On project
timelines, moving a phase or deadline back postpones it (later), bringing it
forward advances it (earlier). Extensions end later, shortenings end earlier.
Include direction words in the quote when adjacent. Never compute a date.

## Examples of the dates field
- "Repousse le lancement de six jours. Échéance fixe." ->
  {"action":"start_keep_end","target":{"quote":"six jours","amount":6,"unit":"days",
    "direction":"later"}}
- "Next year, move the pilot to July 9. Keep its length." ->
  {"action":"move_keep_duration","target":{"quote":"July 9","month":7,"day_quote":"9",
    "day":9,"year":"next","year_quote":"Next year"}}
- "Bring integration forward by nine days" ->
  {"action":"move_keep_duration","target":{"quote":"nine days","amount":9,"unit":"days",
    "direction":"earlier"}}
- "The pilot now ends on August 6" ->
  {"action":"end_only","target":{"quote":"August 6","month":8,"day_quote":"6",
    "day":6,"year":null,"year_quote":null}}
- "The pilot now ends on August 6. Preserve the time we booked." ->
  {"action":"finish_keep_duration","target":{"quote":"August 6","month":8,"day_quote":"6",
    "day":6,"year":null,"year_quote":null}}
- "Postpone just the rollout by seven weeks" ->
  {"action":"move_keep_duration","target":{"quote":"seven weeks","amount":7,"unit":"weeks",
    "direction":"later"}}
- "Prolonger le déploiement de sept semaines" ->
  {"action":"end_only","target":{"quote":"sept semaines","amount":7,"unit":"weeks",
    "direction":"later"}}
- "Use the week commencing 6 November for testing" ->
  {"total_duration":{"quote":"week","amount":1,"unit":"weeks"},
   "start_date":{"quote":"6 November","month":11,"day_quote":"6","day":6,
    "year":null,"year_quote":null}}
- "Begin in twelve days and run for one month" ->
  {"total_duration":{"quote":"one month","amount":1,"unit":"months"},
   "start_date":{"after_today":{"quote":"twelve days","amount":12,"unit":"days"}}}
- "Limiter la mission à sept semaines dès lundi prochain" ->
  {"total_duration":{"quote":"sept semaines","amount":7,"unit":"weeks"},
   "start_date":{"quote":"lundi prochain","anchor":"next_monday"}}
"""
    + MEASUREMENTS
)

ANSWER = (
    """The account lead is replying to a staffing manager's question on an existing request.
Extract only concrete updates that the reply explicitly confirms or provides for existing
request lines (for example: allowing remote work, supplying missing dates, FTE, headcount
or region, agreeing to shift dates or to change the level of a skill).
If the reply is purely conversational, asks for more time, declines the suggested change,
or does not clearly confirm any concrete line update, return edits as an empty list [].
Never invent updates that the reply does not clearly confirm.
Set needs_more_time to true only if the lead postpones the answer, for example to check with
the client first. A refusal, a decision or any information about the question is an answer,
even a partial one: set it to false. When in doubt, set it to false.
If there is only one request line and the reply clearly confirms a change (such as
"ok for remote", "remote is fine", or "let's shift by two weeks"), apply that edit to
that line.

## Short agreements
pending_question tells what "yes", "ok" or "no problem" agrees to. If it asks for one specific
change, return that change and quote the agreement in source_quote. If it only asks for
information, or offers several choices and the reply picks none, return edits as [].

## Skills
skills holds the changes to skills already listed on that line, or [] for none. Match names and
abbreviations to the listed skill_id. min_level 1 is working, 2 is advanced and 3 is expert.
target is the new level when one is named, one_level_lower or one_level_higher when only the
direction is known, preferred when the skill becomes optional and required when it becomes
mandatory.
Example: pending_question "Could we lower the Kubernetes level?", reply "Sure, go ahead" ->
"source_quote":"Sure, go ahead","skills":[{"skill_id":12,"target":"one_level_lower"}]

"""
    + CHANGE
)
