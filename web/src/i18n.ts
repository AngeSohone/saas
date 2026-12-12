import i18n from "i18next";
import { initReactI18next } from "react-i18next";

import en from "./i18n/en";
import fr from "./i18n/fr";

export const LANGUAGES = ["fr", "en"] as const;
const saved = typeof localStorage !== "undefined" ? localStorage.getItem("gnango.lang") : null;

void i18n.use(initReactI18next).init({
  resources: { fr: { translation: fr }, en: { translation: en } },
  lng: saved === "en" ? "en" : "fr",
  fallbackLng: "fr",
  interpolation: { escapeValue: false },
});

i18n.on("languageChanged", (lng) => {
  localStorage.setItem("gnango.lang", lng);
  document.documentElement.lang = lng;
});

export function locale(): string {
  return i18n.language === "en" ? "en-GB" : "fr-FR";
}

export default i18n;
