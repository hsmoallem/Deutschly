"use client";

import React, { useState, useEffect } from "react";
import { BookOpen, BookmarkPlus, Check, X, Volume2 } from "lucide-react";
import AudioPlayerButton from "./AudioPlayerButton";

export interface WordLookupResult {
  originalWord: string;
  lemma: string;
  article: string | null;
  pluralForm: string | null;
  meaningAr: string | null;
  meaningEn: string | null;
  wordType: string | null;
  exampleSentence?: string | null;
  // "book" when the meaning comes from the textbook's own word list,
  // "ai" / "ai-cached" when it was translated because the book never listed it.
  source?: string | null;
  notFromBook?: boolean;
  allMeanings?: string[];
  variants?: {
    article: string | null;
    meaningAr: string | null;
    pluralForm: string | null;
    wordType: string | null;
    exampleSentence: string | null;
    pdfPageRef: number | null;
  }[];
}

const WORD_TYPE_LABELS: Record<string, string> = {
  noun: "Substantiv (Noun)",
  verb: "Verb",
  adjective: "Adjektiv (Adjective)",
  numeral: "Zahlwort (Number)",
  adverb: "Adverb",
  word: "Wort (Word)",
};

export default function DoubleClickWordModal() {
  const [isOpen, setIsOpen] = useState(false);
  const [selectedWord, setSelectedWord] = useState("");
  const [lookupData, setLookupData] = useState<WordLookupResult | null>(null);
  const [activeTab, setActiveTab] = useState<"meaning" | "article">("meaning");
  const [isLoading, setIsLoading] = useState(false);
  const [isSaved, setIsSaved] = useState(false);
  const [alreadySaved, setAlreadySaved] = useState(false);

  useEffect(() => {
    const handleDoubleClick = async (e: MouseEvent) => {
      // Check if target is inside hidden choices container
      const target = e.target as HTMLElement;
      if (target.closest(".hidden-choice-container")) {
        // Disallow dictionary lookup on hidden choices!
        return;
      }

      const selection = window.getSelection();
      const rawText = selection?.toString().trim();

      if (!rawText || rawText.length < 2 || rawText.length > 35) return;
      // Filter out numbers or non-German tokens
      if (!/^[A-Za-zÄÖÜäöüß\-]+$/.test(rawText)) return;

      setSelectedWord(rawText);
      setIsSaved(false);
      setAlreadySaved(false);
      setIsLoading(true);
      setIsOpen(true);
      setLookupData(null);

      try {
        const res = await fetch(`/api/dictionary/lookup?word=${encodeURIComponent(rawText)}`);
        const data = await res.json();
        if (data.success) {
          setLookupData(data.lookup);
          // Ask whether this word is already in the review list, so the button can
          // say so immediately instead of after a wasted second click.
          const base = data.lookup?.lemma || rawText;
          fetch(`/api/vocabulary?type=saved&check=${encodeURIComponent(base)}`)
            .then((r) => r.json())
            .then((d) => {
              if (d?.saved) {
                setIsSaved(true);
                setAlreadySaved(true);
              }
            })
            .catch(() => {});
        }
      } catch (err) {
        console.error("Lookup failed:", err);
      } finally {
        setIsLoading(false);
      }
    };

    window.addEventListener("dblclick", handleDoubleClick);
    return () => window.removeEventListener("dblclick", handleDoubleClick);
  }, []);

  const handleSaveToVocab = async () => {
    if (!lookupData) return;
    try {
      const res = await fetch("/api/vocabulary", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          selectedWord,
          baseWord: lookupData.lemma || selectedWord,
          article: lookupData.article,
          pluralForm: lookupData.pluralForm,
          meaningEn: lookupData.meaningEn || selectedWord,
          meaningAr: lookupData.meaningAr || "انظر القاموس",
          wordType: lookupData.wordType,
        }),
      });
      if (res.ok) {
        const data = await res.json().catch(() => ({}));
        setIsSaved(true);
        // The API answers with a message when the word was already there. Say so,
        // rather than pretending a second save happened.
        if (typeof data?.message === "string" && /already/i.test(data.message)) {
          setAlreadySaved(true);
        }
      }
    } catch (err) {
      console.error("Save vocabulary error:", err);
    }
  };

  if (!isOpen) return null;

  const articleColors: Record<string, string> = {
    der: "bg-blue-100 text-blue-800 border-blue-300",
    die: "bg-red-100 text-red-800 border-red-300",
    das: "bg-emerald-100 text-emerald-800 border-emerald-300",
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/40 backdrop-blur-xs animate-in fade-in duration-150">
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl shadow-2xl max-w-md w-full overflow-hidden">
        {/* Header */}
        <div className="flex items-center justify-between p-4 border-b border-slate-100 dark:border-slate-800 bg-slate-50 dark:bg-slate-800/50">
          <div className="flex items-center space-x-2">
            <BookOpen className="w-5 h-5 text-brand-600" />
            <h3 className="font-semibold text-slate-900 dark:text-white">
              Wörterbuch (Dictionary Lookup)
            </h3>
          </div>
          <button
            onClick={() => setIsOpen(false)}
            className="p-1 rounded-lg text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Content */}
        <div className="p-6">
          <div className="flex items-center justify-between mb-4">
            <div>
              <div className="flex items-center space-x-2">
                <span className="text-2xl font-bold text-slate-900 dark:text-white">
                  {selectedWord}
                </span>
                <AudioPlayerButton text={selectedWord} size="sm" />
              </div>
              {lookupData?.lemma && lookupData.lemma.toLowerCase() !== selectedWord.toLowerCase() && (
                <div className="text-xs text-slate-500 mt-0.5">
                  Grundform (Lemma): <span className="font-medium">{lookupData.lemma}</span>
                </div>
              )}
            </div>

            {lookupData?.article && (
              <span
                className={`px-2.5 py-1 text-xs font-bold rounded-full border ${
                  articleColors[lookupData.article.toLowerCase()] ||
                  "bg-slate-100 text-slate-700"
                }`}
              >
                {lookupData.article.toUpperCase()}
              </span>
            )}
          </div>

          {/* Option Tabs */}
          <div className="flex border-b border-slate-200 dark:border-slate-700 mb-4">
            <button
              onClick={() => setActiveTab("meaning")}
              className={`pb-2 px-3 text-sm font-medium border-b-2 transition-colors ${
                activeTab === "meaning"
                  ? "border-brand-600 text-brand-600 dark:text-brand-400"
                  : "border-transparent text-slate-500 hover:text-slate-700 dark:hover:text-slate-300"
              }`}
            >
              Option A: Meaning (المعنى)
            </button>
            <button
              onClick={() => setActiveTab("article")}
              className={`pb-2 px-3 text-sm font-medium border-b-2 transition-colors ${
                activeTab === "article"
                  ? "border-brand-600 text-brand-600 dark:text-brand-400"
                  : "border-transparent text-slate-500 hover:text-slate-700 dark:hover:text-slate-300"
              }`}
            >
              Option B: German Article (الأداة والجمع)
            </button>
          </div>

          {/* Tab 1: Meaning */}
          {activeTab === "meaning" && (
            <div className="space-y-3">
              <div>
                <span className="text-xs text-slate-400 uppercase tracking-wider">Arabic Definition:</span>
                {isLoading ? (
                  <p className="text-sm text-slate-400 mt-1">Suche läuft …</p>
                ) : lookupData?.meaningAr ? (
                  <p className="text-lg font-arabic font-semibold text-slate-800 dark:text-slate-100 mt-1">
                    {lookupData.meaningAr}
                  </p>
                ) : (
                  <p className="text-sm text-amber-700 dark:text-amber-400 mt-1">
                    Dieses Wort steht nicht im Buchwortschatz, daher gibt es keine Buchbedeutung.
                  </p>
                )}
                {!isLoading && lookupData?.notFromBook && (
                  <p className="mt-1 text-[11px] text-amber-700 dark:text-amber-400">
                    Maschinelle Übersetzung, nicht aus dem Buch · machine translation, not from the book
                  </p>
                )}
                {!isLoading && (lookupData?.allMeanings?.length ?? 0) > 1 && (
                  <p className="mt-1 text-xs text-slate-500">
                    Weitere Bedeutungen: {lookupData?.allMeanings?.slice(1).join(" · ")}
                  </p>
                )}
              </div>
              <div>
                <span className="text-xs text-slate-400 uppercase tracking-wider">Word Type:</span>
                <p className="text-sm font-medium text-slate-700 dark:text-slate-300">
                  {WORD_TYPE_LABELS[(lookupData?.wordType || "word").toLowerCase()] ||
                    lookupData?.wordType ||
                    "Wort (Word)"}
                </p>
              </div>
              {!isLoading && (lookupData?.variants?.length ?? 0) > 1 && (
                <div className="p-3 bg-amber-50 dark:bg-amber-900/20 border border-amber-200 dark:border-amber-800 rounded-xl">
                  <span className="text-xs font-semibold text-amber-800 dark:text-amber-300 block mb-1">
                    Dieses Wort gibt es in mehreren Formen:
                  </span>
                  <ul className="space-y-1">
                    {lookupData?.variants?.map((v, i) => (
                      <li key={i} className="text-xs text-slate-700 dark:text-slate-200">
                        {v.article && (
                          <span
                            className={`inline-block px-1.5 py-0.5 rounded mr-1 font-bold border ${
                              articleColors[(v.article || "").toLowerCase()] ||
                              "bg-slate-100 text-slate-700"
                            }`}
                          >
                            {v.article.toUpperCase()}
                          </span>
                        )}
                        <span className="font-arabic">{v.meaningAr || "(keine Bedeutung)"}</span>
                        {v.pluralForm ? <span className="text-slate-400"> · Pl. …{v.pluralForm}</span> : null}
                        {v.pdfPageRef ? <span className="text-slate-400"> · S. {v.pdfPageRef}</span> : null}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {lookupData?.exampleSentence && (
                <div className="p-3 bg-slate-50 dark:bg-slate-800/60 rounded-xl text-xs text-slate-600 dark:text-slate-400">
                  <span className="font-semibold block mb-1">Beispiel (Example):</span>
                  "{lookupData.exampleSentence}"
                </div>
              )}
            </div>
          )}

          {/* Tab 2: Article & Grammar */}
          {activeTab === "article" && (
            <div className="space-y-3">
              {lookupData?.article ? (
                <>
                  <div className="flex items-center justify-between p-3 bg-slate-50 dark:bg-slate-800 rounded-xl">
                    <span className="text-sm font-medium text-slate-700 dark:text-slate-300">
                      Bestimmter Artikel:
                    </span>
                    <span className="text-base font-bold text-brand-600">
                      {lookupData.article}
                    </span>
                  </div>
                  <div className="flex items-center justify-between p-3 bg-slate-50 dark:bg-slate-800 rounded-xl">
                    <span className="text-sm font-medium text-slate-700 dark:text-slate-300">
                      Singular / Plural:
                    </span>
                    <span className="text-sm font-medium text-slate-900 dark:text-white">
                      {lookupData.lemma} {lookupData.pluralForm ? `(Pl. ..${lookupData.pluralForm})` : ""}
                    </span>
                  </div>
                </>
              ) : (
                <div className="p-4 bg-slate-50 dark:bg-slate-800 rounded-xl text-sm text-slate-600 dark:text-slate-400 text-center">
                  Für dieses Wort gilt kein grammatischer Artikel (z.B. Verb, Adjektiv oder Partikel).
                </div>
              )}
            </div>
          )}

          {/* Footer action */}
          <div className="mt-6 pt-4 border-t border-slate-100 dark:border-slate-800 flex justify-end space-x-2">
            <button
              onClick={handleSaveToVocab}
              disabled={isSaved}
              className={`inline-flex items-center space-x-1.5 px-4 py-2 rounded-xl text-sm font-medium transition-all ${
                isSaved
                  ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
                  : "bg-brand-600 hover:bg-brand-700 text-white shadow-sm shadow-brand-500/20"
              }`}
            >
              {isSaved ? (
                <>
                  <Check className="w-4 h-4" />
                  <span>{alreadySaved ? "Already in your vocabulary" : "Saved in Vocabulary"}</span>
                </>
              ) : (
                <>
                  <BookmarkPlus className="w-4 h-4" />
                  <span>Save to Vocabulary Review</span>
                </>
              )}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
