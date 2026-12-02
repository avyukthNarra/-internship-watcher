"use client";

import { useId, useRef, useState } from "react";

type ChipInputProps = {
  id: string;
  label: string;
  values: string[];
  onChange: (next: string[]) => void;
  placeholder?: string;
  suggestions?: readonly string[];
};

export function ChipInput({ id, label, values, onChange, placeholder, suggestions }: ChipInputProps) {
  const [input, setInput] = useState("");
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const inputRef = useRef<HTMLInputElement>(null);
  const listboxId = useId();

  const existingLower = new Set(values.map((v) => v.toLowerCase()));
  const query = input.trim().toLowerCase();
  const filteredSuggestions = (suggestions ?? []).filter(
    (item) => !existingLower.has(item.toLowerCase()) && (!query || item.toLowerCase().includes(query)),
  );
  const showDropdown = open && filteredSuggestions.length > 0;

  function addItems(rawItems: string[]) {
    const seen = new Set(values.map((v) => v.toLowerCase()));
    const toAdd: string[] = [];
    for (const raw of rawItems) {
      const clean = raw.trim();
      if (!clean) continue;
      const lower = clean.toLowerCase();
      if (seen.has(lower)) continue;
      seen.add(lower);
      toAdd.push(clean);
    }
    if (toAdd.length > 0) {
      onChange([...values, ...toAdd]);
    }
  }

  function removeAt(index: number) {
    onChange(values.filter((_, i) => i !== index));
  }

  function commitSuggestion(value: string) {
    addItems([value]);
    setInput("");
    setActiveIndex(-1);
  }

  function handleInputChange(nextValue: string) {
    if (nextValue.includes(",")) {
      const parts = nextValue.split(",");
      const remainder = parts.pop() ?? "";
      addItems(parts);
      setInput(remainder);
      setActiveIndex(-1);
      return;
    }
    setInput(nextValue);
    setActiveIndex(-1);
    setOpen(true);
  }

  function handleKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === "ArrowDown" && showDropdown) {
      e.preventDefault();
      setActiveIndex((prev) => (prev + 1) % filteredSuggestions.length);
      return;
    }
    if (e.key === "ArrowUp" && showDropdown) {
      e.preventDefault();
      setActiveIndex((prev) => (prev <= 0 ? filteredSuggestions.length - 1 : prev - 1));
      return;
    }
    if (e.key === "Escape") {
      setOpen(false);
      setActiveIndex(-1);
      return;
    }
    if (e.key === "Enter") {
      e.preventDefault();
      if (showDropdown && activeIndex >= 0 && filteredSuggestions[activeIndex]) {
        commitSuggestion(filteredSuggestions[activeIndex]);
      } else if (input.trim()) {
        addItems([input]);
        setInput("");
        setActiveIndex(-1);
      }
      return;
    }
    if (e.key === ",") {
      e.preventDefault();
      if (input.trim()) {
        addItems(input.split(","));
        setInput("");
        setActiveIndex(-1);
      }
      return;
    }
    if (e.key === "Backspace" && input === "" && values.length > 0) {
      e.preventDefault();
      onChange(values.slice(0, -1));
    }
  }

  return (
    <div className="st-field">
      <label className="st-label" htmlFor={id}>
        {label}
      </label>
      <div className="st-chip-field">
        <div
          className="st-chip-box"
          onClick={() => inputRef.current?.focus()}
        >
          {values.map((item, index) => (
            <span className="st-pill" key={`${item.toLowerCase()}-${index}`}>
              <span className="st-pill-text">{item}</span>
              <button
                type="button"
                className="st-pill-remove"
                aria-label={`Remove ${item}`}
                onClick={(e) => {
                  e.stopPropagation();
                  removeAt(index);
                }}
              >
                ×
              </button>
            </span>
          ))}
          <input
            ref={inputRef}
            id={id}
            type="text"
            className="st-chip-input"
            value={input}
            placeholder={values.length === 0 ? placeholder : undefined}
            autoComplete="off"
            role={suggestions?.length ? "combobox" : undefined}
            aria-autocomplete={suggestions?.length ? "list" : undefined}
            aria-expanded={suggestions?.length ? showDropdown : undefined}
            aria-controls={suggestions?.length ? listboxId : undefined}
            onFocus={() => setOpen(true)}
            onBlur={() => {
              setOpen(false);
              setActiveIndex(-1);
            }}
            onChange={(e) => handleInputChange(e.target.value)}
            onKeyDown={handleKeyDown}
          />
        </div>
        {showDropdown && (
          <div id={listboxId} className="st-suggestions" role="listbox" aria-label={`${label} suggestions`}>
            {filteredSuggestions.map((item, idx) => (
              <button
                key={item}
                type="button"
                role="option"
                aria-selected={idx === activeIndex}
                data-active={idx === activeIndex ? "true" : undefined}
                className="st-suggestion"
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => commitSuggestion(item)}
              >
                <span>{item}</span>
                <span className="mono muted">+</span>
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
