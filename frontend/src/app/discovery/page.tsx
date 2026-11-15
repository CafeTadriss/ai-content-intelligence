"use client";

import Link from "next/link";
import { useState } from "react";

import { ErrorState, LoadingBlock, PageHeader } from "@/components/ui";
import { RssFeeds } from "@/components/discovery/rss-feeds";
import { RunHistory } from "@/components/discovery/run-history";
import { RunPanel } from "@/components/discovery/run-panel";
import { SchedulePanel } from "@/components/discovery/schedule-panel";
import { SettingsCards } from "@/components/discovery/settings-cards";
import { apiGet } from "@/lib/api";
import type {
  DiscoveryRun,
  DiscoverySettings,
  Page,
  RssFeed,
  ScheduleOverview,
} from "@/lib/types";
import { useResource } from "@/lib/use-api";

const RUN_PAGE_SIZE = 10;
const FEED_PAGE_SIZE = 20;

export default function DiscoveryPage() {
  const [runsOffset, setRunsOffset] = useState(0);
  const [feedCategoryId, setFeedCategoryId] = useState("");
  const [feedsOffset, setFeedsOffset] = useState(0);

  const settings = useResource<DiscoverySettings[]>("discovery:settings", () =>
    apiGet<DiscoverySettings[]>("/discovery/settings"),
  );
  const runs = useResource<Page<DiscoveryRun>>(`discovery:runs:${runsOffset}`, () =>
    apiGet<Page<DiscoveryRun>>("/discovery/runs", { limit: RUN_PAGE_SIZE, offset: runsOffset }),
  );
  const schedule = useResource<ScheduleOverview>("discovery:schedule", () =>
    apiGet<ScheduleOverview>("/discovery/schedule"),
  );
  const feeds = useResource<Page<RssFeed>>(`discovery:feeds:${feedCategoryId}:${feedsOffset}`, () =>
    apiGet<Page<RssFeed>>("/discovery/rss-feeds", {
      category_id: feedCategoryId || undefined,
      limit: FEED_PAGE_SIZE,
      offset: feedsOffset,
    }),
  );

  const categories = settings.data ?? [];

  function reloadAfterRun() {
    settings.reload();
    runs.reload();
    schedule.reload();
    // A run updates feed check timestamps, status and failure counters.
    feeds.reload();
  }

  return (
    <>
      <PageHeader
        title="کشف خودکار"
        subtitle="تنظیمات هر دسته، اجرای کشف و تاریخچه منابع کشف‌شده"
        actions={
          <Link className="button button-ghost" href="/inputs">
            منابع دستی
          </Link>
        }
      />

      {settings.loading ? <LoadingBlock label="در حال خواندن تنظیمات کشف…" /> : null}
      {settings.error ? <ErrorState message={settings.error} retry={settings.reload} /> : null}
      {settings.data ? <SettingsCards settings={settings.data} /> : null}

      <div className="grid-two">
        <RunPanel categories={categories} onRunSettled={reloadAfterRun} />
        <SchedulePanel
          schedule={schedule.data}
          loading={schedule.loading}
          error={schedule.error}
          reload={schedule.reload}
          onAfterRunDue={reloadAfterRun}
        />
      </div>

      <RunHistory
        runs={runs.data}
        loading={runs.loading}
        error={runs.error}
        reload={runs.reload}
        offset={runsOffset}
        onOffsetChange={setRunsOffset}
      />

      <RssFeeds
        feeds={feeds.data}
        loading={feeds.loading}
        error={feeds.error}
        reload={feeds.reload}
        categories={categories}
        categoryId={feedCategoryId}
        onCategoryChange={(value) => {
          setFeedCategoryId(value);
          setFeedsOffset(0);
        }}
        offset={feedsOffset}
        onOffsetChange={setFeedsOffset}
      />
    </>
  );
}
