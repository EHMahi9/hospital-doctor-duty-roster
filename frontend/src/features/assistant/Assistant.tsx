import { useState, useEffect, useRef } from "react";
import { Sparkles, ArrowUp, ArrowUpRight, ShieldCheck } from "lucide-react";
import { useLocation } from "react-router-dom";
import { api, errorMessage } from "@/api/client";
import { rosterApi } from "@/api/endpoints";
import { Modal } from "@/components/ui/Modal";
import type { UserRole, DutyType, RosterEditPayload } from "@/types/api";
import { isAdminRole } from "@/lib/roles";
import "./assistant.css";

type Item = { id?: number; name?: string; count?: number; limit?: number; day?: string; shift?: DutyType };
type Answer = {
  intent: string | null;
  message: string;
  day: string;
  language: "en" | "bn";
  draft: boolean;
  draft_id?: number;
  draft_revision?: number;
  revision?: number;
  checked: string;
  items: Item[];
  link?: string;
  shift?: DutyType;
  can_review?: boolean;
  reasons?: string;
  more?: boolean;
};
type Turn = { question: string; answer: Answer; offset: number };
type Review = { payload: RosterEditPayload; name: string; link: string };

function localDay(search: string) {
  const p = new URLSearchParams(search);
  const today = new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Dhaka" });
  const y = Number(p.get("year")),
    m = Number(p.get("month"));
  if (!Number.isInteger(y) || y < 2020 || y > 2100 || !Number.isInteger(m) || m < 1 || m > 12) return today;
  const period = y + "-" + String(m).padStart(2, "0");
  const d = p.get("day");
  return d?.startsWith(period + "-") ? d : today.startsWith(period) ? today : period + "-01";
}

export function Assistant({ role }: { role: UserRole }) {
  const [open, setOpen] = useState(false);
  const { search } = useLocation();
  return (
    <>
      <button
        className="tool ask-open"
        aria-label="Roster Assistant"
        title="Ask about this roster"
        onClick={() => setOpen(true)}
      >
        <Sparkles />
        <span>Ask</span>
      </button>
      {open && <Conversation role={role} start={localDay(search)} close={() => setOpen(false)} />}
    </>
  );
}

function Conversation({ role, start, close }: { role: UserRole; start: string; close: () => void }) {
  const admin = isAdminRole(role),
    doctor = role === "doctor";
  const [day, setDay] = useState(start),
    [draft, setDraft] = useState(false);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [input, setInput] = useState(""),
    [error, setError] = useState("");
  const [busy, setBusy] = useState(false),
    [review, setReview] = useState<Review | null>(null);
  const [bn, setBn] = useState(false);
  const latest = useRef<HTMLDivElement>(null);
  const last = turns.at(-1)?.answer;
  const t = (en: string, b: string) => (bn ? b : en);
  useEffect(() => {
    latest.current?.scrollIntoView({ block: "start" });
    if (review) latest.current?.focus({ preventScroll: true });
  }, [turns, review]);
  function reset() {
    setTurns([]);
    setError("");
    setReview(null);
  }
  async function ask(message: string, slot?: Item, offset = 0) {
    if (!message.trim() || busy || review || !day) return;
    setBusy(true);
    setError("");
    try {
      const { data } = await api.post<Answer>("/assistant/ask", {
        message,
        day: slot?.day ?? day,
        draft,
        shift: slot?.shift ?? (last?.day === day ? last.shift : undefined),
        previous: last?.intent,
        offset,
        language: bn ? "bn" : "en",
      });
      setTurns((prev) => [...prev.slice(-9), { question: message, answer: data, offset }]);
      setInput("");
      setBn(data.language === "bn");
      setDay(data.day);
      if (data.intent) setDraft(data.draft);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  async function preview(a: Answer, i: Item) {
    if (
      !admin ||
      busy ||
      !i.id ||
      !i.name ||
      !a.can_review ||
      !a.shift ||
      a.revision === undefined ||
      !a.link
    )
      return;
    const [year, month] = a.day.split("-").map(Number);
    const payload: RosterEditPayload = {
      operation: "assign",
      month,
      year,
      expected_revision: a.revision,
      doctor_id: i.id,
      duty_date: a.day,
      duty_type: a.shift,
      reason: "Administrator reviewed Roster Assistant suggestion",
    };
    setBusy(true);
    setError("");
    try {
      const p = await rosterApi.previewEdit(payload);
      if (!p.allowed || !p.changed) {
        setError(p.message + " " + t("Refresh the suggestions.", "আবার দেখুন।"));
        return;
      }
      setReview({ payload, name: i.name, link: a.link });
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  async function confirm() {
    if (!review || busy) return;
    setBusy(true);
    try {
      await rosterApi.edit(review.payload);
      window.location.assign(review.link);
    } catch (e) {
      setReview(null);
      setError(errorMessage(e));
      setBusy(false);
    }
  }
  const prompts = [
    ...(doctor ? [t("My next shift", "আমার পরের ডিউটি")] : [t("Find gaps", "খালি শিফট")]),
    t("Show schedule", "ডিউটি দেখান"),
    ...(admin ? [t("Eligible doctors", "যোগ্য ডাক্তার"), t("Explain blockers", "কেন বাধা")] : []),
  ];
  return (
    <Modal title="Roster Assistant" side close={close} busy={busy}>
      <div className="assistant">
        <div className="ask-head">
          <Sparkles />
          <div>
            <h2>Roster Assistant</h2>
            <small>{t("Local schedule lookup", "স্থানীয় সময়সূচি")}</small>
          </div>
        </div>
        <div className="ask-controls">
          <input
            type="date"
            aria-label="Roster date"
            min="2020-01-01"
            max="2100-12-31"
            disabled={busy || !!review}
            value={day}
            onChange={(e) => {
              setDay(e.target.value);
              reset();
            }}
          />
          {admin && (
            <select
              aria-label="Schedule source"
              value={draft ? "draft" : "published"}
              disabled={busy || !!review}
              onChange={(e) => {
                setDraft(e.target.value === "draft");
                reset();
              }}
            >
              <option value="published">{t("Published", "প্রকাশিত")}</option>
              <option value="draft">{t("Latest draft", "খসড়া")}</option>
            </select>
          )}
          <button disabled={busy || !!review} onClick={() => setBn(!bn)}>
            {bn ? "EN" : "বাংলা"}
          </button>
        </div>
        <div className="ask-history" aria-live="polite">
          {!turns.length && (
            <div className="ask-intro">
              <Sparkles size={32} />
              <h3>{t("What would you like to check?", "কী জানতে চান?")}</h3>
              <p>
                {doctor
                  ? t(
                      "Check your next duty or pick a date to see your own shifts.",
                      "পরের ডিউটি বা নির্দিষ্ট দিনের শিফট দেখুন।",
                    )
                  : t(
                      "Pick a day to see its duties, or find gaps across the selected month.",
                      "দিনের ডিউটি অথবা নির্বাচিত মাসের খালি শিফট দেখুন।",
                    )}
              </p>
              {admin && (
                <p>
                  {t(
                    "Select a vacancy for ranked suggestions. Only a confirmed preview can change published duties.",
                    "খালি শিফট বেছে পরামর্শ দেখুন। নিশ্চিত করলেই প্রকাশিত ডিউটি বদলাবে।",
                  )}
                </p>
              )}
            </div>
          )}
          {!review &&
            turns.map(({ question, answer: a, offset }, index) => {
              const active = index === turns.length - 1;
              return (
                <div key={index} ref={active ? latest : null}>
                  <div className="ask-question">{question}</div>
                  <div className="ask-answer">
                    <small>
                      {a.draft
                        ? t("Draft", "খসড়া") +
                          (a.draft_id ? " #" + a.draft_id + " · v" + a.draft_revision : "")
                        : t("Published", "প্রকাশিত")}{" "}
                      {a.revision !== undefined && " · r" + a.revision} · {a.day} ·{" "}
                      {new Date(a.checked).toLocaleTimeString("en-GB", { timeZone: "Asia/Dhaka" })} Dhaka
                    </small>
                    <strong>
                      {a.shift && a.shift + " · "}
                      {a.message}
                    </strong>
                    {a.reasons && <p>{a.reasons}</p>}
                    {a.items.map((i, k) => (
                      <div className="ask-item" key={k}>
                        <div>
                          {i.id ? (
                            <>
                              <b>{i.name}</b>
                              <small>
                                {i.count} / {i.limit} {t("monthly duties", "মাসিক ডিউটি")}
                              </small>
                            </>
                          ) : (
                            <>
                              <b>{i.shift}</b>
                              <small>
                                {i.day} {i.name}
                              </small>
                            </>
                          )}
                        </div>
                        {admin && active && a.intent === "gaps" && (
                          <button disabled={busy} onClick={() => ask(prompts[2], i)}>
                            {t("Suggest", "পরামর্শ")}
                          </button>
                        )}
                        {admin && active && a.can_review && i.id && (
                          <button disabled={busy} onClick={() => preview(a, i)}>
                            {t("Preview", "দেখুন")}
                          </button>
                        )}
                      </div>
                    ))}
                    {active && a.more && (
                      <button disabled={busy} onClick={() => ask(question, undefined, offset + 6)}>
                        {t("More gaps", "আরও")}
                      </button>
                    )}
                    {a.link && !review && !busy && (
                      <a href={a.link}>
                        {t("Open roster", "রোস্টার দেখুন")} <ArrowUpRight size={15} />
                      </a>
                    )}
                  </div>
                </div>
              );
            })}
          {review && (
            <div ref={latest} className="ask-review" tabIndex={-1}>
              <ShieldCheck />
              <strong>{t("Confirm published assignment", "প্রকাশিত ডিউটি নিশ্চিত করুন")}</strong>
              <dl>
                <dt>{t("Doctor", "ডাক্তার")}</dt>
                <dd>{review.name}</dd>
                <dt>{t("Duty", "ডিউটি")}</dt>
                <dd>{review.payload.duty_type}</dd>
                <dt>{t("Date", "তারিখ")}</dt>
                <dd>{review.payload.duty_date}</dd>
                <dt>{t("Revision", "সংস্করণ")}</dt>
                <dd>{review.payload.expected_revision}</dd>
              </dl>
              <p>
                {t("This immediately updates the published roster.", "প্রকাশিত রোস্টার এখনই পরিবর্তিত হবে।")}
              </p>
              <button disabled={busy} onClick={() => setReview(null)}>
                {t("Cancel", "বাতিল")}
              </button>{" "}
              <button className="ask-primary" disabled={busy} onClick={confirm}>
                {t("Confirm assignment", "নিশ্চিত করুন")}
              </button>
            </div>
          )}
        </div>
        {error && <p role="alert">{error}</p>}
        {!review && (
          <div className="ask-bottom">
            <div className="ask-prompts">
              {prompts.map((p) => (
                <button key={p} disabled={busy || !day} onClick={() => ask(p)}>
                  {p}
                </button>
              ))}
            </div>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void ask(input);
              }}
            >
              <input
                aria-label="Roster question"
                value={input}
                maxLength={300}
                disabled={busy}
                onChange={(e) => setInput(e.target.value)}
                placeholder={
                  busy ? t("Checking…", "দেখছি…") : t("Ask about this roster…", "রোস্টার নিয়ে প্রশ্ন করুন…")
                }
              />
              <button
                className="ask-primary"
                aria-label="Send question"
                disabled={busy || !input.trim() || !day}
              >
                <ArrowUp size={18} />
              </button>
            </form>
            <small>
              {t("Private to this session · No patient information", "এই সেশনেই সীমিত · রোগীর তথ্য দেবেন না")}
            </small>
          </div>
        )}
      </div>
    </Modal>
  );
}
