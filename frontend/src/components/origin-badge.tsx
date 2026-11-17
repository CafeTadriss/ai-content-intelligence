import { Badge } from "@/components/ui";
import { providerLabel, providerTone } from "@/lib/format";
import type { Topic } from "@/lib/types";

export function OriginBadge({
  provider,
  prefix,
}: {
  provider: string | null | undefined;
  prefix?: string;
}) {
  const label = providerLabel(provider);
  return (
    <Badge tone={providerTone(provider)}>
      {prefix ? `${prefix}: ` : ""}
      {label}
    </Badge>
  );
}

export function originFromMetadata(metadata: Record<string, unknown> | null | undefined): string | null {
  if (!metadata) return null;
  const value = metadata.provider;
  return typeof value === "string" && value.trim() ? value : null;
}

/**
 * Resolve a topic's origin. Automated topics persist the provider on their
 * metadata, while manual/attached topics fall back to the first linked source.
 */
export function topicOrigin(topic: Topic | null | undefined): string | null {
  if (!topic) return null;
  const fromMetadata = originFromMetadata(topic.source_metadata);
  if (fromMetadata) return fromMetadata;
  const fromSource = topic.sources.find((source) => source.provider);
  if (fromSource) return fromSource.provider;
  return null;
}
