export interface AgentLabel {
  label: string;
  tone: string;
}

export const AGENT_LABELS: Record<string, AgentLabel> = {
  therapist: { label: 'Therapist', tone: '#67e8f9' },
  psychologist: { label: 'Psychologist', tone: '#9DBA9C' },
  crisis: { label: 'Crisis Specialist', tone: '#E07A5F' },
  mindfulness: { label: 'Mindfulness Coach', tone: '#B8CDB6' },
};

export function labelFor(internalName: string | null | undefined): AgentLabel | null {
  if (!internalName) return null;
  const k = String(internalName).toLowerCase();
  return AGENT_LABELS[k] || { label: internalName, tone: '#94A0AE' };
}

export function labelsFor(names: string[]): AgentLabel[] {
  return (names || []).map(labelFor).filter(Boolean) as AgentLabel[];
}

export function primaryLabel(names: string[]): AgentLabel {
  if (!names || names.length === 0) return labelFor('therapist')!;
  return labelFor(names[names.length - 1])!;
}
