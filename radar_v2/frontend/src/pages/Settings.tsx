import type { ReactNode } from "react";
import { Moon, Sun } from "lucide-react";
import { GlassHeader } from "@/components/shell/Header";
import { GlassCard, GlassTabs } from "@/components/glass";
import { PageBody } from "@/components/domain";
import { cn } from "@/lib/format";
import { useUi } from "@/store/ui";

export function Settings() {
  const ui = useUi();
  return (
    <>
      <GlassHeader title="Ρυθμίσεις" />
      <PageBody>
        <div className="grid max-w-[880px] gap-3">
          <GlassCard title="Εμφάνιση" bodyClass="divide-y divide-[var(--hairline)] px-4 pb-2">
            <Row label="Θέμα" hint="Σκούρο γυαλί για πολύωρη χρήση, φωτεινό για γραφεία με πολύ φως.">
              <GlassTabs value={ui.theme} onChange={(theme) => ui.set({ theme })} tabs={[{ id: "dark", label: "Σκούρο", icon: Moon }, { id: "light", label: "Φωτεινό", icon: Sun }]} />
            </Row>
            <Row label="Μειωμένη διαφάνεια" hint="Συμπαγείς επιφάνειες αντί για γυαλί. Καλύτερη αντίθεση και λιγότερη επιβάρυνση σε αδύναμες κάρτες γραφικών.">
              <Toggle on={ui.reducedTransparency} onChange={(v) => ui.set({ reducedTransparency: v })} label="Μειωμένη διαφάνεια" />
            </Row>
            <Row label="Μειωμένη κίνηση" hint="Χωρίς κινούμενα στοιχεία και μεταβάσεις. Ακολουθεί αρχικά τη ρύθμιση των Windows.">
              <Toggle on={ui.reducedMotion} onChange={(v) => ui.set({ reducedMotion: v })} label="Μειωμένη κίνηση" />
            </Row>
            <Row label="Πυκνότητα πινάκων" hint="Η πυκνή εμφάνιση χωράει περισσότερες γραμμές σε οθόνες 1366×768.">
              <GlassTabs value={ui.density} onChange={(density) => ui.set({ density })} tabs={[{ id: "comfortable", label: "Άνετη" }, { id: "compact", label: "Πυκνή" }]} />
            </Row>
            <Row label="Γλώσσα" hint="Τα ελληνικά είναι η κύρια γλώσσα. Η δομή για αγγλικά υπάρχει· η πλήρης μετάφραση έρχεται με το Stage B.">
              <GlassTabs value="el" onChange={() => {}} tabs={[{ id: "el", label: "Ελληνικά" }, { id: "en", label: "English", disabled: true }]} />
            </Row>
          </GlassCard>
          <GlassCard title="Λειτουργία εφαρμογής" bodyClass="divide-y divide-[var(--hairline)] px-4 pb-2">
            <Row label="Αυτόματη ανανέωση" hint="Κάθε 30 λεπτά, όπως η τρέχουσα εφαρμογή."><span className="num text-[13px] text-text-2">30 λεπτά</span></Row>
            <Row label="Ειδοποιήσεις Windows, ιστορικό ανάγνωσης, λήψη PDF" hint="Συνεχίζουν από την τρέχουσα εφαρμογή. Περνούν στη νέα με τη σύνδεση στο Python (Stage B), με τα ίδια αρχεία ρυθμίσεων."><span className="text-[13px] text-text-3">Stage B</span></Row>
            <Row label="Αποθήκευση προτιμήσεων" hint="Οι ρυθμίσεις εμφάνισης, τα αγαπημένα και οι στήλες πινάκων αποθηκεύονται τοπικά σε αυτόν τον υπολογιστή."><span className="text-[13px] text-text-3">Τοπικά</span></Row>
          </GlassCard>
        </div>
      </PageBody>
    </>
  );
}

function Row({ label, hint, children }: { label: string; hint: string; children: ReactNode }) {
  return (
    <div className="flex items-center gap-6 py-3.5">
      <div className="min-w-0 flex-1">
        <div className="text-[13.5px] font-medium text-text-1">{label}</div>
        <div className="mt-0.5 max-w-[60ch] text-[12.5px] text-text-3">{hint}</div>
      </div>
      {children}
    </div>
  );
}

export function Toggle({ on, onChange, label }: { on: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <button role="switch" aria-checked={on} aria-label={label} onClick={() => onChange(!on)}
      className={cn("relative h-6 w-11 shrink-0 rounded-full border transition-ui", on ? "border-transparent bg-accent" : "border-line-strong bg-[var(--row-hover)]")}>
      <span className={cn("absolute top-0.5 size-[18px] rounded-full bg-white shadow transition-transform duration-200", on ? "translate-x-[21px]" : "translate-x-0.5")} />
    </button>
  );
}
