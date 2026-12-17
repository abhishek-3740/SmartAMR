// ─────────────────────────────────────────────────────────────────────────────
// Clinical domain constants. Values must match the model's training vocabulary
// (backend/core/species.py MODEL_SPECIES and routes/predict.py ANTIBIOTIC_LABELS).
// The backend accepts case-insensitive input and returns canonical lowercase
// species keys; the frontend sends canonical keys and maps them to friendly
// labels for display.
// ─────────────────────────────────────────────────────────────────────────────

// Canonical lowercase species keys expected by the trained pipeline.
export const BACTERIAL_SPECIES: string[] = [
  'escherichia coli',
  'klebsiella pneumoniae',
  'pseudomonas aeruginosa',
  'acinetobacter baumannii',
  'proteus mirabilis',
  'citrobacter spp',
  'enterobacteria spp',
  'morganella morganii',
  'serratia marcescens',
];

export const SPECIES_LABELS: Record<string, string> = {
  'escherichia coli': 'Escherichia coli',
  'klebsiella pneumoniae': 'Klebsiella pneumoniae',
  'pseudomonas aeruginosa': 'Pseudomonas aeruginosa',
  'acinetobacter baumannii': 'Acinetobacter baumannii',
  'proteus mirabilis': 'Proteus mirabilis',
  'citrobacter spp': 'Citrobacter spp',
  'enterobacteria spp': 'Enterobacteria spp',
  'morganella morganii': 'Morganella morganii',
  'serratia marcescens': 'Serratia marcescens',
};

export const speciesLabel = (species: string): string => {
  const canonical = species.trim().toLowerCase();
  return SPECIES_LABELS[canonical] ?? species;
};

// Human-readable names for the model's antibiotic columns (routes/predict.py).
export const ANTIBIOTIC_NAMES: Record<string, string> = {
  'AMX/AMP': 'Amoxicillin / Ampicillin',
  AMC: 'Amoxicillin–Clavulanate',
  CZ: 'Cefazolin',
  FOX: 'Cefoxitin',
  'CTX/CRO': 'Cefotaxime / Ceftriaxone',
  IPM: 'Imipenem',
  GEN: 'Gentamicin',
  AN: 'Amikacin',
  'Acide nalidixique': 'Nalidixic acid',
  ofx: 'Ofloxacin',
  CIP: 'Ciprofloxacin',
  C: 'Chloramphenicol',
  'Co-trimoxazole': 'Co-trimoxazole',
  Furanes: 'Nitrofurantoin (Furanes)',
  colistine: 'Colistin',
};

export const antibioticLabel = (code: string): string =>
  ANTIBIOTIC_NAMES[code] ? `${ANTIBIOTIC_NAMES[code]} (${code})` : code;

export const GENDER_OPTIONS = [
  { value: 1, label: 'Male' },
  { value: 0, label: 'Female' },
];

export const YES_NO_OPTIONS = [
  { value: 1, label: 'Yes' },
  { value: 0, label: 'No' },
];

export const MONTH_OPTIONS = [
  { value: 1, label: 'January' },
  { value: 2, label: 'February' },
  { value: 3, label: 'March' },
  { value: 4, label: 'April' },
  { value: 5, label: 'May' },
  { value: 6, label: 'June' },
  { value: 7, label: 'July' },
  { value: 8, label: 'August' },
  { value: 9, label: 'September' },
  { value: 10, label: 'October' },
  { value: 11, label: 'November' },
  { value: 12, label: 'December' },
];

export const CLINICAL_DISCLAIMER =
  'SmartAMR is a clinical decision-support tool. Predictions are model estimates and must not replace a physician’s judgment or confirmatory laboratory testing.';
