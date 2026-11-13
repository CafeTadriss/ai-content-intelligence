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

Produce exactly these fields, using the exact key names from the output contract:
- "summary": a concise summary of what the sources collectively establish.
- "why_matters": why this topic matters to the CaféTadris audience.
- "key_facts": at least two items, each an object with "statement" and "source_indexes".
- "claims": at least one important claim as an object with "statement" and "source_indexes".
- "evidence": at least one supporting evidence item as an object with "statement" and "source_indexes".
- "examples": practical examples only when supported by a source; otherwise [].
- "statistics": important numbers only when explicitly present in a source; otherwise []. Each item must be an object with "statement", "value" and "source_indexes".
- "audience_questions": two to ten plain strings the content should answer.
- "content_angle": one recommended content angle as a single string.
- "suggested_cta": one call to action that does not invent course URLs or product capabilities.

Every source_index must refer to a number shown in [SOURCE n] blocks. Use the smallest sufficient citation set.
Use only the ten keys listed above; do not rename or add keys.
Return only the JSON object.
