import { parseDate } from "./format";

export type Urgency = "urgent" | "soon" | "ok" | "closed" | "unknown";

/** Same thresholds the sales team already uses: < 3 days urgent, < 10 days approaching. */
export const URGENT_DAYS = 3;
export const SOON_DAYS = 10;

export interface DeadlineInfo {
  urgency: Urgency;
  days: number | null;        // fractional days left (negative = closed)
  label: string;              // "2 ημ. 4 ώρ.", "έληξε", "—"
  short: string;              // "2ημ", "5ώ"
}

export function deadlineInfo(deadline: string | null | undefined, now = Date.now()): DeadlineInfo {
  const d = parseDate(deadline);
  if (!d) return { urgency: "unknown", days: null, label: "—", short: "—" };
  const ms = d.getTime() - now;
  const days = ms / 86_400_000;
  if (ms <= 0) return { urgency: "closed", days, label: "Έληξε", short: "έληξε" };
  const totalH = Math.floor(ms / 3_600_000);
  const dd = Math.floor(totalH / 24);
  const hh = totalH % 24;
  const label = dd > 0 ? `${dd} ημ. ${hh} ώρ.` : totalH > 0 ? `${totalH} ώρ.` : `${Math.max(1, Math.floor(ms / 60000))} λεπ.`;
  const short = dd > 0 ? `${dd}ημ` : `${Math.max(totalH, 1)}ώ`;
  return { urgency: days < URGENT_DAYS ? "urgent" : days < SOON_DAYS ? "soon" : "ok", days, label, short };
}

export const URGENCY_TEXT: Record<Urgency, string> = {
  urgent: "Επείγει",
  soon: "Πλησιάζει",
  ok: "Άνετα",
  closed: "Έληξε",
  unknown: "Χωρίς προθεσμία",
};
