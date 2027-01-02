import { Construction } from "lucide-react";
import { GlassHeader } from "@/components/shell/Header";
import { EmptyState, GlassCard } from "@/components/glass";
import { navItem } from "@/components/shell/nav";
import { t } from "@/i18n";
import type { Page } from "@/store/router";

/** Honest placeholder: says what is coming and where the information lives today. No mock content. */
export function ComingSoon({ page }: { page: Page }) {
  const item = navItem(page);
  const Icon = item?.icon ?? Construction;
  return (
    <>
      <GlassHeader title={item ? t(item.label) : "Σύντομα"} />
      <div className="flex flex-1 items-start pt-6">
        <GlassCard className="w-full max-w-[640px]">
          <EmptyState icon={Icon} title="Σύντομα διαθέσιμο">
            <span className="block max-w-[52ch]">{item?.soon ?? "Αυτή η ενότητα δεν έχει υλοποιηθεί ακόμη."}</span>
          </EmptyState>
        </GlassCard>
      </div>
    </>
  );
}
