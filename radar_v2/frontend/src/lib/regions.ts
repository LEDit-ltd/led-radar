/**
 * geoBoundaries GRC ADM2 shapeName  ->  ELSTAT region name used by the municipalities database.
 * One-to-one, written by hand from the two official name lists; no geometry is touched.
 */
export const GEO_TO_REGION: Record<string, string> = {
  "Anatolikis Makedonias kai Thr*": "ΑΝΑΤΟΛΙΚΗΣ ΜΑΚΕΔΟΝΙΑΣ ΚΑΙ ΘΡΑΚΗΣ",
  "Kentrikis Makedonias": "ΚΕΝΤΡΙΚΗΣ ΜΑΚΕΔΟΝΙΑΣ",
  "Dytikis Makedonias": "ΔΥΤΙΚΗΣ ΜΑΚΕΔΟΝΙΑΣ",
  Ipeiroy: "ΗΠΕΙΡΟΥ",
  Thessalias: "ΘΕΣΣΑΛΙΑΣ",
  "Stereas Elladas": "ΣΤΕΡΕΑΣ ΕΛΛΑΔΑΣ",
  "Ionion Nison": "ΙΟΝΙΩΝ ΝΗΣΩΝ",
  "Dytikis Elladas": "ΔΥΤΙΚΗΣ ΕΛΛΑΔΑΣ",
  Peloponnisoy: "ΠΕΛΟΠΟΝΝΗΣΟΥ",
  Attikis: "ΑΤΤΙΚΗΣ",
  "Voreioy Aigaioy": "ΒΟΡΕΙΟΥ ΑΙΓΑΙΟΥ",
  "Notioy Aigaioy": "ΝΟΤΙΟΥ ΑΙΓΑΙΟΥ",
  Kritis: "ΚΡΗΤΗΣ",
  "Agion Oros": "ΑΓΙΟΝ ΟΡΟΣ", // self-governing, no municipalities in the registry
};

/** Display names (nominative, sentence case) for the genitive registry names. */
export const REGION_LABEL: Record<string, string> = {
  "ΑΝΑΤΟΛΙΚΗΣ ΜΑΚΕΔΟΝΙΑΣ ΚΑΙ ΘΡΑΚΗΣ": "Αν. Μακεδονία & Θράκη",
  "ΚΕΝΤΡΙΚΗΣ ΜΑΚΕΔΟΝΙΑΣ": "Κεντρική Μακεδονία",
  "ΔΥΤΙΚΗΣ ΜΑΚΕΔΟΝΙΑΣ": "Δυτική Μακεδονία",
  "ΗΠΕΙΡΟΥ": "Ήπειρος",
  "ΘΕΣΣΑΛΙΑΣ": "Θεσσαλία",
  "ΣΤΕΡΕΑΣ ΕΛΛΑΔΑΣ": "Στερεά Ελλάδα",
  "ΙΟΝΙΩΝ ΝΗΣΩΝ": "Ιόνια Νησιά",
  "ΔΥΤΙΚΗΣ ΕΛΛΑΔΑΣ": "Δυτική Ελλάδα",
  "ΠΕΛΟΠΟΝΝΗΣΟΥ": "Πελοπόννησος",
  "ΑΤΤΙΚΗΣ": "Αττική",
  "ΒΟΡΕΙΟΥ ΑΙΓΑΙΟΥ": "Βόρειο Αιγαίο",
  "ΝΟΤΙΟΥ ΑΙΓΑΙΟΥ": "Νότιο Αιγαίο",
  "ΚΡΗΤΗΣ": "Κρήτη",
  "ΑΓΙΟΝ ΟΡΟΣ": "Άγιον Όρος",
};

export const regionLabel = (r: string | null | undefined) => (r ? REGION_LABEL[r] ?? r : "—");
