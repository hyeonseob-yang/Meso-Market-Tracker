"use server";

import { logError } from "@/lib/cloudwatch";

import type { NewsPost } from "./components/gameEventLanes";

const NEWS_POSTS_QUERY = `
  query NewsPosts($since: String, $until: String) {
    newsPosts(since: $since, until: $until) {
      id
      title
      url
      gameEvents { id kind name startAt endAt startApproximate eventGroupId }
      eventGroups { id name startAt endAt }
    }
  }
`;

// Cached like fetchPrices; News Posts are scraped once a day.
export async function fetchNewsPosts(since?: string, until?: string): Promise<NewsPost[]> {
  const response = await fetch(`${process.env.BACKEND_URL}/price`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ query: NEWS_POSTS_QUERY, variables: { since, until } }),
    next: { revalidate: 300 },
  });

  if (!response.ok) {
    await logError("backend error", response.status, await response.text());
    return [];
  }

  const { data, errors } = await response.json();

  if (errors || !data?.newsPosts) {
    await logError("GraphQL errors:", errors);
    return [];
  }

  return data.newsPosts as NewsPost[];
}
