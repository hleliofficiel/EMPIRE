"use client";

import { createContext, useContext, useEffect, useMemo, useState } from "react";
import en from "./locales/en";
import ar from "./locales/ar";
import fr from "./locales/fr";
import de from "./locales/de";
import tr from "./locales/tr";
import zh from "./locales/zh";
import ru from "./locales/ru";
import es from "./locales/es";

export const LANGUAGES = [
  { code: "en", native: "English", dir: "ltr" },
  { code: "ar", native: "العربية", dir: "rtl" },
  { code: "fr", native: "Français", dir: "ltr" },
  { code: "de", native: "Deutsch", dir: "ltr" },
  { code: "tr", native: "Türkçe", dir: "ltr" },
  { code: "zh", native: "中文", dir: "ltr" },
  { code: "ru", native: "Русский", dir: "ltr" },
  { code: "es", native: "Español", dir: "ltr" },
];

export const CATALOGS = { en, ar, fr, de, tr, zh, ru, es };
export const DEFAULT_LANGUAGE = "en";
const STORAGE_KEY = "empire_lang";

const I18nContext = createContext({
  lang: DEFAULT_LANGUAGE,
  dir: "ltr",
  setLang: () => {},
  t: (key) => key,
  languages: LANGUAGES,
});

function dirOf(code) {
  return (LANGUAGES.find((item) => item.code === code) || LANGUAGES[0]).dir;
}

export function I18nProvider({ children }) {
  const [lang, setLangState] = useState(DEFAULT_LANGUAGE);

  useEffect(() => {
    try {
      const saved = window.localStorage.getItem(STORAGE_KEY);
      if (saved && CATALOGS[saved]) setLangState(saved);
      else if (typeof navigator !== "undefined") {
        const base = (navigator.language || "en").slice(0, 2).toLowerCase();
        if (CATALOGS[base]) setLangState(base);
      }
    } catch {
      /* storage may be blocked; English is the fallback */
    }
  }, []);

  useEffect(() => {
    const dir = dirOf(lang);
    document.documentElement.lang = lang;
    document.documentElement.dir = dir;
    try {
      window.localStorage.setItem(STORAGE_KEY, lang);
    } catch {
      /* ignore storage errors */
    }
  }, [lang]);

  const value = useMemo(() => {
    const catalog = CATALOGS[lang] || en;
    function t(key, vars) {
      let text = catalog[key] ?? en[key] ?? key;
      if (vars) {
        for (const [name, replacement] of Object.entries(vars)) {
          text = text.replaceAll(`{${name}}`, String(replacement));
        }
      }
      return text;
    }
    return { lang, dir: dirOf(lang), setLang: setLangState, t, languages: LANGUAGES };
  }, [lang]);

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n() {
  return useContext(I18nContext);
}

export function LanguageSwitcher({ className = "" }) {
  const { lang, setLang, languages, t } = useI18n();
  return (
    <label className={className} style={{ display: "block" }}>
      <span className="muted" style={{ fontSize: 12, display: "block", marginBottom: 4 }}>
        {t("common.language")}
      </span>
      <select aria-label={t("common.language")} value={lang} onChange={(event) => setLang(event.target.value)}>
        {languages.map((item) => (
          <option key={item.code} value={item.code}>
            {item.native}
          </option>
        ))}
      </select>
    </label>
  );
}
