import { getLocales } from "expo-localization";
import i18n from "i18next";
import { initReactI18next } from "react-i18next";

import en from "./en";
import fr from "./fr";

export const LANGUAGES = ["fr", "en"] as const;
const device = getLocales()[0]?.languageCode;

void i18n.use(initReactI18next).init({
  resources: { fr: { translation: fr }, en: { translation: en } },
  lng: device === "en" ? "en" : "fr",
  fallbackLng: "fr",
  interpolation: { escapeValue: false },
});

export const locale = () => (i18n.language === "en" ? "en-US" : "fr-FR");
export default i18n;
