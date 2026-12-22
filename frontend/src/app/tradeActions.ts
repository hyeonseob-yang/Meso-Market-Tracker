"use server";

import { postToBackend } from "@/lib/backend";
import { logError } from "@/lib/cloudwatch";
import { createClient } from "@/lib/supabase/server";

export type TradeSide = "BUY" | "SELL";

export type Trade = {
  id: number;
  side: TradeSide;
  amount100m: number;
  price: number;
  tradedAt: string;
  note: string;
  total: number;
  fee: number | null;
  net: number | null;
};

export type TradeProfit = { profit: number; average: number; averageAt: string };

const GENERIC_ERROR = "Something went wrong - try again.";
const TRADE_FIELDS = "id side amount100m price tradedAt note total fee net";

const TRADE_LOG_QUERY = `query { myTrades { ${TRADE_FIELDS} } myTradeProfit { profit average averageAt } }`;
const RECORD_TRADE_MUTATION = `
  mutation Record($side: TradeSide!, $amount100m: Int!, $price: Int!, $tradedAt: String!, $note: String!) {
    recordTrade(side: $side, amount100m: $amount100m, price: $price, tradedAt: $tradedAt, note: $note) {
      ${TRADE_FIELDS}
    }
  }
`;
const DELETE_TRADE_MUTATION = `mutation Delete($id: Int!) { deleteTrade(id: $id) }`;

async function authHeaders(): Promise<Record<string, string>> {
  const supabase = await createClient();
  const {
    data: { session },
  } = await supabase.auth.getSession();

  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (session?.access_token) {
    headers["Authorization"] = `Bearer ${session.access_token}`;
  }
  return headers;
}

// The Trade Log and Profit in one request. `profit` is null when unavailable: no
// Price Reading has an Average yet, or the request failed. A field that failed
// comes back empty without discarding the other.
export async function fetchTradeLog(): Promise<{ trades: Trade[]; profit: TradeProfit | null }> {
  const response = await postToBackend(await authHeaders(), { query: TRADE_LOG_QUERY });
  if (!response) return { trades: [], profit: null };
  if (!response.ok) {
    await logError("backend error", response.status, await response.text());
    return { trades: [], profit: null };
  }

  const { data, errors } = await response.json();
  if (errors) await logError("GraphQL errors:", errors);
  return {
    trades: (data?.myTrades ?? []) as Trade[],
    profit: (data?.myTradeProfit ?? null) as TradeProfit | null,
  };
}

export async function recordTrade(
  side: TradeSide,
  amount100m: number,
  price: number,
  tradedAt: string,
  note: string,
): Promise<{ trade: Trade | null; error: string | null }> {
  const response = await postToBackend(await authHeaders(), {
    query: RECORD_TRADE_MUTATION,
    variables: { side, amount100m, price, tradedAt, note },
  });

  if (!response) return { trade: null, error: GENERIC_ERROR };
  if (!response.ok) {
    await logError("backend error", response.status, await response.text());
    return { trade: null, error: GENERIC_ERROR };
  }

  const { data, errors } = await response.json();
  if (errors || !data?.recordTrade) {
    await logError("GraphQL errors:", errors);
    return { trade: null, error: errors?.[0]?.message ?? GENERIC_ERROR };
  }
  return { trade: data.recordTrade as Trade, error: null };
}

export async function deleteTrade(id: number): Promise<{ ok: boolean; error: string | null }> {
  const response = await postToBackend(await authHeaders(), { query: DELETE_TRADE_MUTATION, variables: { id } });

  if (!response) return { ok: false, error: GENERIC_ERROR };
  if (!response.ok) {
    await logError("backend error", response.status, await response.text());
    return { ok: false, error: GENERIC_ERROR };
  }

  const { data, errors } = await response.json();
  if (errors) {
    await logError("GraphQL errors:", errors);
    return { ok: false, error: errors[0]?.message ?? GENERIC_ERROR };
  }
  if (!data?.deleteTrade) {
    return { ok: false, error: "That Trade no longer exists." };
  }
  return { ok: true, error: null };
}
