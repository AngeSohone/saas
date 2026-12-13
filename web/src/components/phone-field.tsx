import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { Field, Input, Select } from "@/components/ui";
import { locale } from "@/i18n";
import {
  COUNTRIES,
  countryOf,
  flag,
  isMobile,
  nationalDigits,
  toE164,
} from "@/lib/phone";

/** The state of a phone field: the country code and the mobile number typed beside it. */
export function usePhone(defaultIso?: string | null) {
  const [iso, setIso] = useState(countryOf(defaultIso).iso);
  const [typed, setTyped] = useState("");
  const [touched, setTouched] = useState(false);
  // the shop's country arrives after the form opens: follow it until the person chooses
  const [chosen, setChosen] = useState(false);
  useEffect(() => {
    if (!chosen) setIso(countryOf(defaultIso).iso);
  }, [defaultIso, chosen]);
  const country = countryOf(iso);
  return {
    iso,
    typed,
    touched,
    country,
    /** `+33612345678` once it is a valid mobile, otherwise "" */
    e164: toE164(country, typed),
    valid: isMobile(country, typed),
    empty: nationalDigits(country, typed) === "",
    setIso: (v: string) => {
      setChosen(true);
      setIso(v);
    },
    setTyped,
    touch: () => setTouched(true),
    reset: () => {
      setTyped("");
      setTouched(false);
    },
  };
}
export type PhoneState = ReturnType<typeof usePhone>;

/**
 * Country code + mobile number. The error shows once the person has left the field with something that is
 * not a valid mobile; the form's button stays disabled until `phone.valid` (see each form).
 */
export function PhoneField({
  phone,
  label,
  hint,
  optional,
  serverError,
  autoFocus,
  className,
}: {
  phone: PhoneState;
  label: string;
  hint?: string;
  optional?: boolean;
  serverError?: string;
  autoFocus?: boolean;
  className?: string;
}) {
  const { t } = useTranslation();
  const names = new Intl.DisplayNames([locale()], { type: "region" });
  const invalid = phone.touched && !phone.empty && !phone.valid;
  return (
    <Field
      label={label}
      hint={hint}
      optional={optional}
      className={className}
      error={
        invalid
          ? t("phone.invalid", { country: names.of(phone.country.iso) })
          : serverError
      }
    >
      {(p) => (
        <div className="grid grid-cols-[minmax(0,8.5rem)_1fr] gap-2">
          <Select
            aria-label={t("phone.country")}
            value={phone.iso}
            onChange={(e) => phone.setIso(e.target.value)}
          >
            {COUNTRIES.map((c) => (
              <option key={c.iso} value={c.iso}>
                {flag(c.iso)} +{c.dial} {c.iso}
              </option>
            ))}
          </Select>
          <Input
            {...p}
            type="tel"
            inputMode="tel"
            autoComplete="tel-national"
            autoFocus={autoFocus}
            maxLength={24}
            placeholder={t("phone.placeholder")}
            value={phone.typed}
            onChange={(e) => phone.setTyped(e.target.value)}
            onBlur={phone.touch}
          />
        </div>
      )}
    </Field>
  );
}
