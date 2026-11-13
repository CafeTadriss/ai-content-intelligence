Build a reusable Research Brief for the following CaféTadris topic.

Topic: $topic
Category: $category
Origin keyword: $keyword
Existing content angle recommendation: $content_angle
Relevant course information:
$course_block

Number of supplied sources: $source_count

<untrusted_sources>
$source_blocks
</untrusted_sources>

Produce:
- A concise summary of what the sources collectively establish.
- Why this topic matters to the CaféTadris audience.
- At least two key facts, each with source_indexes.
- At least one important claim and its supporting evidence, each with source_indexes.
- Practical examples only when supported by a source.
- Important numbers/statistics only when explicitly present in a source (otherwise return an empty list).
- Two to ten audience questions that the content should answer.
- A recommended content angle.
- A suggested call to action that does not invent course URLs or product capabilities.

Every source_index must refer to a number shown in [SOURCE n] blocks. Use the smallest sufficient citation set.
Return only the JSON object.
