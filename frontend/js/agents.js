/* Caller-facing labels for the four mesh agents.
 *
 * The backend stores agents_traversed as ["therapist", "psychologist",
 * "crisis", "mindfulness"]. The frontend was designed with friendlier
 * names ("Talk", "Breath", etc.) but those don't quite cover the four
 * specialists. We harmonize here so every page renders the same labels. */

(function () {
  window.kensho = window.kensho || {};

  // Internal name → user-facing label + accent color (must match the
  // tailwind colors used in index.html and Profile.html).
  const AGENT_LABELS = {
    therapist: { label: "Therapist", tone: "#67e8f9" },
    psychologist: { label: "Psychologist", tone: "#9DBA9C" },
    crisis: { label: "Crisis Specialist", tone: "#E07A5F" },
    mindfulness: { label: "Mindfulness Coach", tone: "#B8CDB6" },
  };

  function labelFor(internalName) {
    if (!internalName) return null;
    const k = String(internalName).toLowerCase();
    return AGENT_LABELS[k] || { label: internalName, tone: "#94A0AE" };
  }

  /** Render an agents_traversed array as a list of labels. */
  function labelsFor(internalNames) {
    return (internalNames || []).map(labelFor).filter(Boolean);
  }

  /** Pick a single representative label for a session. We use the LAST
   * specialist that ran — that's the one whose voice closed the call. */
  function primaryLabel(internalNames) {
    if (!internalNames || internalNames.length === 0) {
      return labelFor("therapist"); // safe default
    }
    return labelFor(internalNames[internalNames.length - 1]);
  }

  window.kensho.agents = { labelFor, labelsFor, primaryLabel, AGENT_LABELS };
})();
