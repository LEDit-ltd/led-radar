import { CircleCheck, CircleAlert, Database, Globe, HardDrive } from "lucide-react";
import { GlassHeader } from "@/components/shell/Header";
import { GlassBadge, GlassCard } from "@/components/glass";
import { PageBody } from "@/components/domain";
import { dateTime, number, relative } from "@/lib/format";
import { useCompetitors, useMeta, useMunicipalities, useTenders, useUserState } from "@/data/queries";

export function Sources() {
  const meta = useMeta();
  const tenders = useTenders();
  const comps = useCompetitors();
  const munis = useMunicipalities();
  const user = useUserState();
  const origin = meta.data?.feed_origin;
  const o = typeof origin === "string" ? { tenders: origin, competitors: origin } : origin;
  const items = [
    { icon: Globe, name: "Διαγωνισμοί (ΚΗΜΔΗΣ, TED)", ok: !!tenders.data, where: o?.tenders, when: tenders.updated, detail: `${tenders.rows.filter((r) => r.status === "open").length} ανοιχτοί · ${tenders.rows.filter((r) => r.status === "closed").length} πρόσφατοι` },
    { icon: Globe, name: "Αναθέσεις ανταγωνιστών (Διαύγεια)", ok: !!comps.model, where: o?.competitors, when: comps.model?.updated, detail: `${number(comps.model?.companies.length)} εταιρείες · ${number(comps.model?.awards.length)} αναθέσεις` },
    { icon: Database, name: "Βάση δήμων (SQLite, μόνο ανάγνωση)", ok: !!munis.model, where: munis.model?.raw.database_file, when: munis.model?.raw.database_modified, detail: munis.model ? `${number(munis.model.stats.total)} δήμοι · ${number(munis.model.stats.contacts)} επαφές` : "δεν βρέθηκε" },
    { icon: HardDrive, name: "Ιστορικό ανάγνωσης της τρέχουσας εφαρμογής", ok: !!user.data, where: user.data?.source, when: undefined, detail: `${number(user.data?.seen.length)} αναγνωσμένοι διαγωνισμοί` },
  ];
  return (
    <>
      <GlassHeader title="Πηγές δεδομένων" />
      <PageBody>
        <div className="grid max-w-[1100px] gap-3">
          <GlassCard title="Πηγές" bodyClass="divide-y divide-[var(--hairline)] px-4 pb-2">
            {items.map((i) => (
              <div key={i.name} className="flex items-center gap-4 py-3.5">
                <i.icon size={18} strokeWidth={1.6} className="shrink-0 text-text-3" aria-hidden />
                <div className="min-w-0 flex-1">
                  <div className="text-[13.5px] font-medium">{i.name}</div>
                  <div className="truncate text-[12px] text-text-3" title={i.where ?? ""}>{i.where ?? "—"}</div>
                </div>
                <div className="text-right text-[12.5px]">
                  <div className="text-text-2">{i.detail}</div>
                  {i.when && <div className="num text-text-3">{dateTime(i.when)} · {relative(i.when)}</div>}
                </div>
                {i.ok ? <GlassBadge tone="success" icon={CircleCheck}>Διαθέσιμη</GlassBadge> : <GlassBadge tone="danger" icon={CircleAlert}>Μη διαθέσιμη</GlassBadge>}
              </div>
            ))}
          </GlassCard>
          <GlassCard title="Πώς φτάνουν τα δεδομένα σε αυτό το πρωτότυπο" bodyClass="px-4 pb-4 text-[13px] leading-relaxed text-text-2">
            <p className="max-w-[75ch]">
              Το <code>radar_v2/services/snapshot_export.py</code> διαβάζει το δημόσιο feed (ή την offline μνήμη της τρέχουσας εφαρμογής), τη βάση δήμων σε λειτουργία μόνο
              ανάγνωσης και το ιστορικό ανάγνωσης, και γράφει ένα τοπικό αντίγραφο στο <code>%LOCALAPPDATA%\LEDitRadar\radar_v2\snapshot</code>, έξω από το δημόσιο αποθετήριο.
              Τελευταία εξαγωγή: <span className="num">{meta.data ? dateTime(meta.data.exported_at) : "—"}</span>.
            </p>
            <p className="mt-2 max-w-[75ch]">Στο Stage B την ίδια διεπαφή την εξυπηρετεί η Python μέσω QWebChannel, με σταθερή λίστα εντολών. Καμία εντολή shell δεν εκτίθεται στο περιβάλλον.</p>
          </GlassCard>
        </div>
      </PageBody>
    </>
  );
}
