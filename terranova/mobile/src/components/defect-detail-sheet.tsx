import { useEffect, useRef, useState } from 'react';
import {
  Image,
  Modal,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';

import type { FieldAssessment } from '@/lib/api-types';
import {
  ASSESSMENT_CHOICES,
  assessmentLabel,
  assessmentState,
  canMarkResolved,
  canPropose,
  canUndoResolve,
  canWithdraw,
  proposeBlockedReason,
  resolveBlockedReason,
  reviewLabel,
} from '@/lib/assessment';
import type { DefectDetail } from '@/lib/db/sync';
import { assessmentReasonProblem } from '@/lib/db/outbox-payload';
import {
  bearingLabel,
  distanceMeters,
  formatDistance,
  type LatLng,
} from '@/lib/nav';
import { severityColor, severityLabel } from '@/lib/severity';
import { thermalFallbackText } from '@/lib/thermal-fallback';

/** Tap-to-detail sheet for a defect (M4 β.3 + M5). Shows the cached thermal
 * image + severity / Δtemp / recommended action / status, the defect's position
 * relative to the tech (distance + bearing), and the field actions — Mark
 * resolved / Undo / Add photo, and "Flag for the office" (field proposes,
 * office confirms) — all offline-queued via the parent. */

interface Props {
  defect: DefectDetail | null;
  onClose: () => void;
  /** Offline-queue a mark-resolved for this defect (parent calls queueResolve
   * + refreshes the mirror). */
  onResolve: (defectId: string) => void;
  /** Offline-queue an un-resolve (revert to "new") — for an accidental tap. */
  onUnresolve: (defectId: string) => void;
  /** Capture + offline-queue a resolution photo (M5 β.2). */
  onAddPhoto: (defectId: string) => void;
  /** Offline-queue a field assessment with its reason. Returns false when the
   * parent refused to queue it (blank reason). */
  onAssess: (defectId: string, assessment: FieldAssessment, reason: string) => boolean;
  /** Offline-queue a withdrawal of an unreviewed assessment. */
  onWithdrawAssessment: (defectId: string) => void;
  /** The tech's live location, for the relative-position readout (M5). */
  userLocation?: LatLng | null;
}

function relativePosition(
  defect: DefectDetail,
  userLocation: LatLng | null | undefined,
): string | null {
  if (defect.lat == null || defect.lng == null) return null;
  if (!userLocation) return 'Locating you…';
  const target = { lat: defect.lat, lng: defect.lng };
  const dist = formatDistance(distanceMeters(userLocation, target));
  return `${dist} ${bearingLabel(userLocation, target)} of you`;
}

export function DefectDetailSheet({
  defect,
  onClose,
  onResolve,
  onUnresolve,
  onAddPhoto,
  onAssess,
  onWithdrawAssessment,
  userLocation,
}: Props) {
  const [imageFailed, setImageFailed] = useState(false);
  // The "flag for the office" form. No pre-selected choice: a required
  // three-way pick with a default biases toward whichever option is first,
  // and the first one retires the finding once confirmed.
  const [flagging, setFlagging] = useState(false);
  const [choice, setChoice] = useState<FieldAssessment | null>(null);
  const [reason, setReason] = useState('');
  const [reasonProblem, setReasonProblem] = useState<string | null>(null);

  // 🔴 Form state belongs to ONE finding. The Modal only toggles `visible`;
  // the component instance — and its state — survives a close, and the
  // parent closes it without going through `close()` (after Mark resolved,
  // or when a pull deletes the open finding). Without this reset the next
  // finding opened with the previous one's reason pre-filled, one tap from
  // being sent against the wrong module. Keyed on the id, not on open/close,
  // so a draft SURVIVES a stray backdrop tap on the same finding — field input
  // typed one-handed in the sun should not vanish to a mis-tap.
  const lastId = useRef<string | null>(null);
  useEffect(() => {
    const id = defect?.id ?? null;
    if (id !== null && id !== lastId.current) {
      setFlagging(false);
      setChoice(null);
      setReason('');
      setReasonProblem(null);
      setImageFailed(false);
      lastId.current = id;
    }
  }, [defect?.id]);

  // Prefer the on-device copy. `thermalImageUrl` is a 900-second presigned link
  // from the last sync; on site it has almost always expired, and rendering it
  // produces a 403 that the old fallback copy blamed on being offline.
  const thermalSource = defect ? defect.thermalImageLocalUri ?? defect.thermalImageUrl : null;

  const close = () => {
    onClose();
  };

  const submitFlag = (defectId: string) => {
    if (!choice) return;
    const problem = assessmentReasonProblem(reason);
    if (problem) {
      setReasonProblem(problem);
      return;
    }
    if (onAssess(defectId, choice, reason)) {
      setFlagging(false);
      setChoice(null);
      setReason('');
      setReasonProblem(null);
    } else {
      setReasonProblem('That could not be queued. Check the reason and try again.');
    }
  };

  return (
    <Modal
      visible={defect != null}
      transparent
      animationType="slide"
      onRequestClose={close}
    >
      <Pressable style={styles.backdrop} onPress={close}>
        {/* Stop taps on the card from closing the sheet. */}
        <Pressable style={styles.card} onPress={() => {}}>
          {defect ? (
            <ScrollView showsVerticalScrollIndicator={false} keyboardShouldPersistTaps="handled">
              <View style={styles.headerRow}>
                <View style={styles.badgeRow}>
                  <View
                    style={[
                      styles.dot,
                      { backgroundColor: severityColor(defect.severity) },
                    ]}
                  />
                  <Text style={styles.title}>
                    {severityLabel(defect.severity)}
                  </Text>
                  <Text style={styles.status}>· {defect.status}</Text>
                </View>
                <Pressable onPress={close} hitSlop={12}>
                  <Text style={styles.close}>Close</Text>
                </Pressable>
              </View>

              {thermalSource && !imageFailed ? (
                <Image
                  source={{ uri: thermalSource }}
                  style={styles.image}
                  resizeMode="cover"
                  onError={() => setImageFailed(true)}
                />
              ) : (
                <View style={[styles.image, styles.imageFallback]}>
                  <Text style={styles.muted}>{thermalFallbackText(defect)}</Text>
                </View>
              )}

              {defect.deltaTempC != null ? (
                <Row label="Δ Temperature" value={`${defect.deltaTempC.toFixed(1)}°C`} />
              ) : null}
              {defect.recommendedAction ? (
                <Row label="Recommended action" value={defect.recommendedAction} />
              ) : null}
              {defect.notes ? <Row label="Notes" value={defect.notes} /> : null}
              {defect.resolvedAt ? (
                <Row
                  label="Resolved"
                  value={new Date(defect.resolvedAt).toLocaleString()}
                />
              ) : null}

              <AssessmentStatus defect={defect} />

              {relativePosition(defect, userLocation) ? (
                <View style={styles.positionRow}>
                  <View style={styles.youDot} />
                  <Text style={styles.positionText}>
                    {relativePosition(defect, userLocation)}
                  </Text>
                </View>
              ) : null}

              <View style={styles.actions}>
                {canUndoResolve(defect) ? (
                  <Pressable
                    style={[styles.actionBtn, styles.resolvedPill]}
                    onPress={() => onUnresolve(defect.id)}
                  >
                    <Text style={styles.resolvedPillText}>✓ Resolved · Undo</Text>
                  </Pressable>
                ) : canMarkResolved(defect) ? (
                  <Pressable
                    style={[styles.actionBtn, styles.resolveBtn]}
                    onPress={() => onResolve(defect.id)}
                  >
                    <Text style={styles.resolveText}>Mark resolved</Text>
                  </Pressable>
                ) : null}
              </View>
              {resolveBlockedReason(defect) ? (
                <Text style={styles.blocked}>{resolveBlockedReason(defect)}</Text>
              ) : null}

              {canWithdraw(defect) ? (
                <Pressable
                  style={styles.secondaryBtn}
                  onPress={() => onWithdrawAssessment(defect.id)}
                >
                  <Text style={styles.secondaryText}>Withdraw the flag</Text>
                </Pressable>
              ) : null}

              {canPropose(defect) && !flagging ? (
                <Pressable style={styles.secondaryBtn} onPress={() => setFlagging(true)}>
                  <Text style={styles.secondaryText}>⚑ Flag for the office…</Text>
                </Pressable>
              ) : null}
              {proposeBlockedReason(defect) ? (
                <Text style={styles.blocked}>{proposeBlockedReason(defect)}</Text>
              ) : null}

              {canPropose(defect) && flagging ? (
                <View style={styles.flagForm}>
                  <Text style={styles.flagTitle}>Flag for the office</Text>
                  <Text style={styles.muted}>
                    Sent to the office for review. Nothing changes on this finding until they answer.
                  </Text>
                  {ASSESSMENT_CHOICES.map((c) => (
                    <Pressable
                      key={c.value}
                      style={[styles.choice, choice === c.value && styles.choiceOn]}
                      onPress={() => setChoice(c.value)}
                      accessibilityRole="radio"
                      accessibilityState={{ selected: choice === c.value }}
                    >
                      <Text style={[styles.choiceLabel, choice === c.value && styles.choiceLabelOn]}>
                        {c.label}
                      </Text>
                      <Text style={styles.choiceHint}>{c.hint}</Text>
                    </Pressable>
                  ))}
                  <TextInput
                    style={styles.reasonInput}
                    placeholder="Why? (required — what you saw at the module)"
                    placeholderTextColor="#9ca3af"
                    value={reason}
                    onChangeText={(t) => {
                      setReason(t);
                      if (reasonProblem) setReasonProblem(null);
                    }}
                    multiline
                    maxLength={4000}
                  />
                  {reasonProblem ? <Text style={styles.problem}>{reasonProblem}</Text> : null}
                  <View style={styles.actions}>
                    <Pressable
                      style={[styles.actionBtn, styles.cancelBtn]}
                      onPress={() => {
                        setFlagging(false);
                        setReasonProblem(null);
                      }}
                    >
                      <Text style={styles.cancelText}>Cancel</Text>
                    </Pressable>
                    <Pressable
                      style={[styles.actionBtn, styles.flagBtn, !choice && styles.flagBtnOff]}
                      onPress={() => submitFlag(defect.id)}
                      disabled={!choice}
                      accessibilityState={{ disabled: !choice }}
                    >
                      <Text style={styles.resolveText}>
                        {choice ? 'Send to the office' : 'Pick one above'}
                      </Text>
                    </Pressable>
                  </View>
                </View>
              ) : null}

              <Pressable
                style={styles.photoBtn}
                onPress={() => onAddPhoto(defect.id)}
              >
                <Text style={styles.photoText}>＋ Add resolution photo</Text>
              </Pressable>
            </ScrollView>
          ) : null}
        </Pressable>
      </Pressable>
    </Modal>
  );
}

/** Where the technician's proposal stands, in one line the office would also
 * recognise: pending, confirmed (and what that did), or rejected (the finding
 * is real; the proposal stays as the record of what was said). */
function AssessmentStatus({ defect }: { defect: DefectDetail }) {
  const state = assessmentState(defect);
  if (state === 'none') return null;
  const what = assessmentLabel(defect.fieldAssessment) ?? 'Flagged';
  let headline: string;
  let tone: 'pending' | 'confirmed' | 'rejected';
  if (state === 'pending') {
    headline = `⚑ Flagged: ${what} — awaiting the office`;
    tone = 'pending';
  } else if (state === 'confirmed') {
    headline = `${reviewLabel('confirmed')}: ${what}`;
    tone = 'confirmed';
  } else {
    headline = `${reviewLabel('rejected')}: ${what} — the finding stands`;
    tone = 'rejected';
  }
  return (
    <View style={[styles.assessBox, styles[`assess_${tone}`]]}>
      <Text style={styles.assessHeadline}>{headline}</Text>
      {defect.fieldAssessmentReason ? (
        <Text style={styles.assessReason}>“{defect.fieldAssessmentReason}”</Text>
      ) : null}
      {defect.fieldAssessmentReviewedAt ? (
        <Text style={styles.muted}>
          Reviewed {new Date(defect.fieldAssessmentReviewedAt).toLocaleString()}
        </Text>
      ) : null}
    </View>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <View style={styles.row}>
      <Text style={styles.rowLabel}>{label}</Text>
      <Text style={styles.rowValue}>{value}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  backdrop: {
    flex: 1,
    justifyContent: 'flex-end',
    backgroundColor: 'rgba(0,0,0,0.4)',
  },
  card: {
    backgroundColor: '#ffffff',
    borderTopLeftRadius: 20,
    borderTopRightRadius: 20,
    padding: 20,
    maxHeight: '85%',
  },
  headerRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    marginBottom: 12,
  },
  badgeRow: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  dot: { width: 12, height: 12, borderRadius: 6 },
  title: { fontSize: 18, fontWeight: '700' },
  status: { fontSize: 14, color: '#6b7280' },
  close: { color: '#1e3a5f', fontWeight: '600' },
  image: {
    width: '100%',
    height: 200,
    borderRadius: 12,
    marginBottom: 12,
    backgroundColor: '#f3f4f6',
  },
  imageFallback: { alignItems: 'center', justifyContent: 'center' },
  muted: { color: '#9ca3af', fontSize: 13 },
  row: { paddingVertical: 8, borderTopWidth: 0.5, borderTopColor: '#e5e7eb' },
  rowLabel: { fontSize: 12, color: '#6b7280', marginBottom: 2 },
  rowValue: { fontSize: 15, color: '#111827' },
  actions: { flexDirection: 'row', gap: 10, marginTop: 16, marginBottom: 8 },
  actionBtn: {
    flex: 1,
    borderRadius: 10,
    paddingVertical: 14,
    alignItems: 'center',
  },
  positionRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    marginTop: 12,
  },
  youDot: {
    width: 12,
    height: 12,
    borderRadius: 6,
    backgroundColor: '#2563eb',
    borderWidth: 2,
    borderColor: '#ffffff',
  },
  positionText: { fontSize: 15, color: '#1e3a5f', fontWeight: '600' },
  resolveBtn: { backgroundColor: '#15803d' },
  resolveText: { color: '#ffffff', fontWeight: '600', fontSize: 15 },
  resolvedPill: { backgroundColor: '#dcfce7' },
  resolvedPillText: { color: '#15803d', fontWeight: '600', fontSize: 15 },
  blocked: { color: '#6b7280', fontSize: 13, marginBottom: 6 },
  secondaryBtn: {
    marginTop: 8,
    borderRadius: 10,
    paddingVertical: 12,
    alignItems: 'center',
    borderWidth: 1,
    borderColor: '#b45309',
  },
  secondaryText: { color: '#b45309', fontWeight: '600', fontSize: 15 },
  photoBtn: {
    marginTop: 10,
    borderRadius: 10,
    paddingVertical: 12,
    alignItems: 'center',
    borderWidth: 1,
    borderColor: '#1e3a5f',
  },
  photoText: { color: '#1e3a5f', fontWeight: '600', fontSize: 15 },
  assessBox: {
    marginTop: 12,
    padding: 12,
    borderRadius: 10,
    gap: 4,
  },
  assess_pending: { backgroundColor: '#fef3c7' },
  assess_confirmed: { backgroundColor: '#e5e7eb' },
  assess_rejected: { backgroundColor: '#fee2e2' },
  assessHeadline: { fontSize: 14, fontWeight: '600', color: '#111827' },
  assessReason: { fontSize: 14, color: '#374151', fontStyle: 'italic' },
  flagForm: {
    marginTop: 12,
    padding: 12,
    borderRadius: 10,
    backgroundColor: '#f9fafb',
    gap: 8,
  },
  flagTitle: { fontSize: 16, fontWeight: '700', color: '#111827' },
  choice: {
    padding: 10,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: '#e5e7eb',
    backgroundColor: '#ffffff',
  },
  choiceOn: { borderColor: '#b45309', backgroundColor: '#fffbeb' },
  choiceLabel: { fontSize: 15, fontWeight: '600', color: '#111827' },
  choiceLabelOn: { color: '#b45309' },
  choiceHint: { fontSize: 12, color: '#6b7280', marginTop: 2 },
  reasonInput: {
    minHeight: 72,
    borderWidth: 1,
    borderColor: '#d1d5db',
    borderRadius: 8,
    padding: 10,
    fontSize: 15,
    color: '#111827',
    textAlignVertical: 'top',
    backgroundColor: '#ffffff',
  },
  problem: { color: '#b91c1c', fontSize: 13 },
  cancelBtn: { backgroundColor: '#e5e7eb' },
  cancelText: { color: '#111827', fontWeight: '600', fontSize: 15 },
  flagBtn: { backgroundColor: '#b45309' },
  flagBtnOff: { backgroundColor: '#d1d5db' },
});
