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
- A named day relative to today uses an anchor. Use next_workweek for a whole
  upcoming working week. An unspecified day within a week needs clarification.
- A wait from today until a date uses after_today. It is separate from task length.
- A duration is the total length of a task. Quote the count AND its unit together.
  Read number words as integers. Keep days, weeks and months in their original unit.
  Never estimate a vague span, convert units or compute a resulting date.

## Allocation per person
Keep effort separate from dates, task length and headcount. Quote just the rate
and its work unit. A weekly rate describes effort, never task length.
- For a single session its length in hours or minutes is effort. Duration is
  null. A range of possible rates is uncertain. Never pick one alternative.
- Use fte for a share of working time. For a fraction in words or digits extract
  its two integers and cite the words for time or capacity in basis_quote.
  Never divide. Use a numeric amount for a stated decimal FTE.
- Keep percent, days_per_week, hours_per_week, hours and minutes in the stated unit.
- Named full_time, half_time and unquantified part_time have amount null.
  Never assume part time means half time or that an unspecified rate is full time.

## Examples of individual fields
Calendar targets
- "du 3 au 20 mai 2028" -> {"start_date":{"quote":"3","month":5,"day":3,
  "day_quote":"3","year":null,"year_quote":null},"end_date":{"quote":"20 mai 2028",
  "month":5,"day":20,"day_quote":"20","year":2028,"year_quote":"2028"}}
- "early June next year" -> {"quote":"early June next year","month":6,"day":null,
  "day_quote":null,"year":"next","year_quote":"next year"}
- "le onze septembre" -> {"quote":"le onze septembre","month":9,"day":11,
  "day_quote":"onze","year":null,"year_quote":null}
- "el próximo sábado" -> {"quote":"el próximo sábado","anchor":"next_saturday"}
- "dans huit jours" -> {"after_today":{"quote":"huit jours","amount":8,"unit":"days"}}

Measurements
- "trois quarts de son temps" -> {"effort":{"quote":"trois quarts de son temps",
  "unit":"fte","amount":{"numerator":3,"denominator":4,"basis_quote":"temps"}}}
- "2/3 FTE" -> {"effort":{"quote":"2/3 FTE","unit":"fte",
  "amount":{"numerator":2,"denominator":3,"basis_quote":"FTE"}}}
- "0.6 FTE for five months" -> {"effort":{"quote":"0.6 FTE","unit":"fte","amount":0.6},
  "duration":{"quote":"five months","amount":5,"unit":"months"}}
- "un jour par semaine pendant sept semaines" -> {"effort":{"quote":"un jour par semaine",
  "unit":"days_per_week","amount":1},"duration":{"quote":"sept semaines","amount":7,"unit":"weeks"}}
- "a 75-minute briefing" -> {"effort":{"quote":"75-minute","unit":"minutes","amount":75},
  "duration":null}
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
For a start and duration, set end_date=null. For an explicit range use both
dates and duration=null. Repeat a single event's exact day in both dates.
For work spanning the next workweek, use next_workweek for both boundaries.
For a one-off workshop at an unspecified time that week, leave both dates null
and still extract the effort in hours or minutes.

## Location and skills
Carry the shared project region across phases unless another is stated. Copy
the location from raw_text into location_quote. A customer name is not a location.
Without evidence leave both location_quote and region_code null. NA means North
America. Default remote_ok to false.
Include the entire task clause in source_quote, even a task before the headcount.
Map each task to the most specific catalog skill. Copy the full supporting clause
into context_quote, then the short original phrase into matched_from. Preserve
inflections, articles and attached prepositions. Keep delivery skills off discovery
unless explicitly requested. Do not infer language or industry from location or
input language. A language skill needs an explicit proficiency request. Quote the
language separately. Preferences use required=false. Levels are 1 working
(default), 2 experienced, 3 expert.
"""
    + MEASUREMENTS
)

CHANGE = (
    """## Changes to the current plan
Read change in full. Resolve each target by meaning across languages. Use one
edit per affected line_id. Scoping and discovery are preparation. Delivery and
implementation refer to the main work. Exclude phases mentioned only to keep
them intact. An explicit whole-plan instruction affects every line. Repeat its
entire source_quote for each affected line. Include constraints in later sentences.
Keep untouched fields null. Preserve all requested changes together. For a new
total use headcount and for additions or removals use headcount_delta.
Use effort only for an explicit new rate per person. For an approximate month
keep the month with day=null. If any target, direction or quantity is ambiguous
or conflicting, return no edits. Never drop one part of a change.

## Schedule operation per line
Use dates=null when the schedule is unchanged. Otherwise choose ONE shape.
- A shift or a single boundary uses action and target. Read all constraints on
  THIS phase. Extending BY an amount, cutting time off or changing the finish
  means end_only. A new start with a fixed deadline means start_keep_end. Moving a
  phase or keeping its length means move_keep_duration, even with a staffing change.
  A new start defaults to move_keep_duration. Keeping another phase does not fix this
  phase's deadline. Never copy a stored end date to preserve duration.
- A replacement length (how long IN TOTAL) uses total_duration and start_date.
  A null start keeps the stored start. Never put extra time in total_duration.
- Use start_date and end_date together only when BOTH are explicitly replaced.
  A replacement workweek uses next_workweek for both.
For a target date use the stated calendar reference. For a shift from a stored
date use a positive amount in the original unit with direction. Postponement
and extension mean later. Bringing forward and shortening mean earlier.
Include direction words in the quote when adjacent. Never compute a date.

## Examples of the dates field
- "Repousse le lancement de six jours. Échéance fixe." ->
  {"action":"start_keep_end","target":{"quote":"six jours","amount":6,"unit":"days",
    "direction":"later"}}
- "Start the pilot on July 9 with a larger team. Same length." ->
  {"action":"move_keep_duration","target":{"quote":"July 9","month":7,"day":9,
    "day_quote":"9","year":null,"year_quote":null}}
- "Finish nine days sooner" ->
  {"action":"end_only","target":{"quote":"nine days sooner","amount":9,"unit":"days",
    "direction":"earlier"}}
- "Ajouter sept semaines à la mission" ->
  {"action":"end_only","target":{"quote":"sept semaines","amount":7,"unit":"weeks",
    "direction":"later"}}
- "Limiter la mission à sept semaines en tout" ->
  {"start_date":null,"total_duration":{"quote":"sept semaines","amount":7,"unit":"weeks"}}
"""
    + MEASUREMENTS
)
