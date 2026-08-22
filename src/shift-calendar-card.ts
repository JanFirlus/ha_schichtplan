/**
 * TypeScript source for shift-calendar-card.
 *
 * Build with `npm run build` (esbuild) to produce dist/shift-calendar-card.js.
 * The shipped dist/ file is the maintained build output; keep this source in
 * sync when changing behaviour so a future CI build stays reproducible.
 */
import type { HomeAssistant, PersonInfo, ShiftCalendarCardConfig, ShiftEventDto } from "./types";

const CARD_VERSION = "1.0.0";
const DAY_MS = 24 * 60 * 60 * 1000;
const WEEKDAY_LABELS_DE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"];
const WEEKDAY_LABELS_EN = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function startOfDay(date: Date): Date {
  const d = new Date(date);
  d.setHours(0, 0, 0, 0);
  return d;
}

function addDays(date: Date, days: number): Date {
  return new Date(date.getTime() + days * DAY_MS);
}

function formatTime(isoString: string): string {
  return new Date(isoString).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function escapeHtml(text: string | null | undefined): string {
  const div = document.createElement("div");
  div.textContent = text ?? "";
  return div.innerHTML;
}

export class ShiftCalendarCard extends HTMLElement {
  private _config!: Required<ShiftCalendarCardConfig>;
  private _hassInternal?: HomeAssistant;
  private _anchor = startOfDay(new Date());
  private _eventsByPerson: Record<string, ShiftEventDto[]> = {};
  private _persons: PersonInfo[] = [];
  private _fetchedWindow: string | null = null;
  private _lastEntityStamps: Record<string, string | null> = {};
  private _error: string | null = null;

  static getConfigElement(): HTMLElement {
    return document.createElement("shift-calendar-card-editor");
  }

  static getStubConfig(): ShiftCalendarCardConfig {
    return {
      type: "custom:shift-calendar-card",
      title: "Schichtplan",
      persons: [],
      days: 7,
      show_time: true,
      show_shift_type: true,
      show_location: true,
      show_weekends: true,
    };
  }

  constructor() {
    super();
    this.attachShadow({ mode: "open" });
  }

  setConfig(config: ShiftCalendarCardConfig): void {
    if (!config || !Array.isArray(config.persons)) {
      throw new Error("shift-calendar-card: 'persons' must be a list of person IDs");
    }
    this._config = {
      title: "Schichtplan",
      days: 7,
      start_of_week: "monday",
      show_weekends: true,
      show_location: true,
      show_time: true,
      show_shift_type: true,
      show_description: false,
      show_free_days: true,
      show_empty_days: true,
      compact: false,
      hide_past_days: false,
      highlight_vacation: true,
      click_action: { action: "more-info" },
      ...config,
    } as Required<ShiftCalendarCardConfig>;
    this._render();
  }

  set hass(hass: HomeAssistant) {
    this._hassInternal = hass;
    void this._maybeFetch();
  }

  get hass(): HomeAssistant | undefined {
    return this._hassInternal;
  }

  connectedCallback(): void {
    void this._maybeFetch();
  }

  getCardSize(): number {
    return this._config?.compact ? 3 : 5;
  }

  private async _maybeFetch(): Promise<void> {
    const hass = this._hassInternal;
    if (!hass || !this._config) return;

    if (!this._persons.length) {
      try {
        const persons = await hass.callApi<PersonInfo[]>("GET", "shift_calendar/persons");
        this._persons = this._config.persons.length
          ? persons.filter((p) => this._config.persons.includes(p.person_id))
          : persons.filter((p) => p.active);
      } catch {
        this._error = "Personen konnten nicht geladen werden.";
        this._render();
        return;
      }
    }

    const start = addDays(this._anchor, -1);
    const end = addDays(this._anchor, this._config.days + 1);
    const windowKey = `${start.getTime()}-${end.getTime()}`;

    const stampsChanged = this._persons.some((p) => {
      const state = hass.states[p.entity_id];
      const stamp = state ? state.last_updated : null;
      return this._lastEntityStamps[p.person_id] !== stamp;
    });

    if (this._fetchedWindow === windowKey && !stampsChanged) return;
    this._fetchedWindow = windowKey;
    for (const p of this._persons) {
      const state = hass.states[p.entity_id];
      this._lastEntityStamps[p.person_id] = state ? state.last_updated : null;
    }

    try {
      const results = await Promise.all(
        this._persons.map((p) =>
          hass
            .callApi<ShiftEventDto[]>(
              "GET",
              `shift_calendar/${p.person_id}/events?start=${encodeURIComponent(
                start.toISOString()
              )}&end=${encodeURIComponent(end.toISOString())}`
            )
            .catch(() => [] as ShiftEventDto[])
        )
      );
      this._eventsByPerson = {};
      this._persons.forEach((p, idx) => {
        this._eventsByPerson[p.person_id] = results[idx] || [];
      });
      this._error = null;
    } catch {
      this._error = "Termine konnten nicht geladen werden.";
    }
    this._render();
  }

  private _visibleDays(): Date[] {
    const days: Date[] = [];
    const startOffset = this._config.start_of_week === "sunday" ? 0 : 1;
    let cursor = this._anchor;
    if (this._config.days >= 7) {
      const jsDay = cursor.getDay();
      const diff = (jsDay - startOffset + 7) % 7;
      cursor = addDays(cursor, -diff);
    }
    for (let i = 0; i < this._config.days; i++) {
      const day = addDays(cursor, i);
      const jsDay = day.getDay();
      const isWeekend = jsDay === 0 || jsDay === 6;
      if (!this._config.show_weekends && isWeekend) continue;
      days.push(day);
    }
    return days;
  }

  private _eventsOnDay(personId: string, day: Date): ShiftEventDto[] {
    const dayStart = startOfDay(day).getTime();
    const dayEnd = dayStart + DAY_MS;
    return (this._eventsByPerson[personId] || []).filter((event) => {
      const start = new Date(event.start).getTime();
      const end = new Date(event.end).getTime();
      return start < dayEnd && end > dayStart;
    });
  }

  private _onNav(direction: number | "today"): void {
    if (direction === "today") {
      this._anchor = startOfDay(new Date());
    } else {
      this._anchor = addDays(this._anchor, direction * this._config.days);
    }
    this._fetchedWindow = null;
    void this._maybeFetch();
    this._render();
  }

  private _onCellClick(entityId: string): void {
    const action = this._config.click_action || { action: "more-info" };
    if (action.action === "none") return;
    if (action.action === "navigate" && action.navigation_path) {
      history.pushState(null, "", action.navigation_path);
      window.dispatchEvent(new CustomEvent("location-changed", { bubbles: true, composed: true }));
      return;
    }
    this.dispatchEvent(
      new CustomEvent("hass-more-info", { detail: { entityId }, bubbles: true, composed: true })
    );
  }

  private _render(): void {
    if (!this.shadowRoot || !this._config) return;

    const days = this._visibleDays();
    const today = startOfDay(new Date()).getTime();
    const labels = this._hassInternal?.language === "de" ? WEEKDAY_LABELS_DE : WEEKDAY_LABELS_EN;

    const style = `
      <style>
        :host { display: block; }
        ha-card { padding: 16px; }
        .header { display: flex; align-items: center; justify-content: space-between; margin-bottom: 12px; }
        .title { font-size: 1.2em; font-weight: 500; color: var(--primary-text-color); }
        .nav { display: flex; gap: 4px; }
        .nav button {
          border: none; background: var(--secondary-background-color, #eee);
          color: var(--primary-text-color); border-radius: 6px; padding: 4px 10px; cursor: pointer;
          font-size: 0.9em;
        }
        table { border-collapse: collapse; width: 100%; table-layout: fixed; }
        th, td { text-align: center; padding: ${this._config.compact ? "2px" : "6px"}; vertical-align: top; }
        th { font-weight: 500; color: var(--secondary-text-color); font-size: 0.85em; }
        th.today, td.today-col { background: var(--state-icon-active-color, rgba(3,169,244,0.08)); border-radius: 6px; }
        .person-col { text-align: left; font-weight: 500; color: var(--primary-text-color); white-space: nowrap; }
        .cell {
          border-radius: 6px; padding: ${this._config.compact ? "2px 4px" : "6px 4px"};
          margin: 2px 0; cursor: pointer; font-size: ${this._config.compact ? "0.75em" : "0.85em"};
          line-height: 1.3;
        }
        .cell.empty { color: var(--disabled-text-color); }
        .cell .name { font-weight: 600; }
        .cell .meta { font-size: 0.85em; opacity: 0.85; }
        .past { opacity: 0.45; }
        .error { color: var(--error-color, red); padding: 8px 0; }
      </style>
    `;

    const headerCells = days
      .map((day) => {
        const isToday = startOfDay(day).getTime() === today;
        return `<th class="${isToday ? "today" : ""}">${labels[(day.getDay() + 6) % 7]}<br>${day.getDate()}.${
          day.getMonth() + 1
        }.</th>`;
      })
      .join("");

    const rows = this._persons
      .map((person) => {
        const cells = days
          .map((day) => {
            const events = this._eventsOnDay(person.person_id, day).filter(
              (e) => this._config.show_free_days || e.shift_category !== "free"
            );
            const isToday = startOfDay(day).getTime() === today;
            const isPast = this._config.hide_past_days && startOfDay(day).getTime() < today;

            if (!events.length) {
              if (!this._config.show_empty_days) return `<td class="${isToday ? "today-col" : ""}"></td>`;
              return `<td class="${isToday ? "today-col" : ""} ${isPast ? "past" : ""}">
                <div class="cell empty">${this._config.show_free_days ? "Frei" : ""}</div>
              </td>`;
            }

            const content = events
              .map((event) => {
                const bg = event.color || person.color || "#03a9f4";
                const parts = [`<div class="name">${escapeHtml(event.shift_name || event.summary)}</div>`];
                if (this._config.show_time && !event.all_day) {
                  parts.push(`<div class="meta">${formatTime(event.start)}–${formatTime(event.end)}</div>`);
                }
                if (this._config.show_location && event.location) {
                  parts.push(`<div class="meta">${escapeHtml(event.location)}</div>`);
                }
                if (this._config.show_description && event.description) {
                  parts.push(`<div class="meta">${escapeHtml(event.description)}</div>`);
                }
                return `<div class="cell" data-entity="${person.entity_id}" style="background:${bg}22;border-left:3px solid ${bg}">${parts.join(
                  ""
                )}</div>`;
              })
              .join("");

            return `<td class="${isToday ? "today-col" : ""} ${isPast ? "past" : ""}">${content}</td>`;
          })
          .join("");
        return `<tr><td class="person-col">${escapeHtml(person.person_name)}</td>${cells}</tr>`;
      })
      .join("");

    this.shadowRoot.innerHTML = `
      ${style}
      <ha-card>
        <div class="header">
          <div class="title">${escapeHtml(this._config.title)}</div>
          <div class="nav">
            <button data-nav="-1">&lt;</button>
            <button data-nav="today">Heute</button>
            <button data-nav="1">&gt;</button>
          </div>
        </div>
        ${this._error ? `<div class="error">${escapeHtml(this._error)}</div>` : ""}
        <table>
          <thead><tr><th></th>${headerCells}</tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </ha-card>
    `;

    this.shadowRoot.querySelectorAll<HTMLButtonElement>("[data-nav]").forEach((button) => {
      button.addEventListener("click", () => {
        const value = button.getAttribute("data-nav");
        this._onNav(value === "today" ? "today" : parseInt(value || "0", 10));
      });
    });
    this.shadowRoot.querySelectorAll<HTMLElement>(".cell[data-entity]").forEach((cell) => {
      cell.addEventListener("click", () => this._onCellClick(cell.getAttribute("data-entity") || ""));
    });
  }
}

export class ShiftCalendarCardEditor extends HTMLElement {
  private _config: ShiftCalendarCardConfig | undefined;
  private _hassInternal?: HomeAssistant;

  setConfig(config: ShiftCalendarCardConfig): void {
    this._config = { ...config };
    this._render();
  }

  set hass(hass: HomeAssistant) {
    this._hassInternal = hass;
    this._render();
  }

  private _availablePersons(): { person_id: string; name: string }[] {
    if (!this._hassInternal) return [];
    return Object.keys(this._hassInternal.states)
      .filter((entityId) => entityId.startsWith("calendar.schichtplan_"))
      .map((entityId) => ({
        person_id: entityId.replace("calendar.schichtplan_", ""),
        name:
          (this._hassInternal!.states[entityId].attributes.friendly_name as string | undefined) ||
          entityId,
      }));
  }

  private _emit(): void {
    this.dispatchEvent(
      new CustomEvent("config-changed", { detail: { config: this._config }, bubbles: true, composed: true })
    );
  }

  private _render(): void {
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    if (!this._config || !this.shadowRoot) return;
    const persons = this._availablePersons();
    const selected = new Set(this._config.persons || []);

    this.shadowRoot.innerHTML = `
      <style>
        .row { margin: 8px 0; display: flex; flex-direction: column; gap: 4px; }
        label { font-size: 0.9em; color: var(--primary-text-color); }
        input[type="text"], input[type="number"] { padding: 6px; border-radius: 4px; border: 1px solid var(--divider-color, #ccc); }
        .checks { display: flex; flex-wrap: wrap; gap: 8px; }
        .checks label { display: flex; align-items: center; gap: 4px; font-size: 0.9em; }
      </style>
      <div class="row">
        <label>Titel</label>
        <input type="text" id="title" value="${escapeHtml(this._config.title || "")}" />
      </div>
      <div class="row">
        <label>Personen</label>
        <div class="checks">
          ${
            persons
              .map(
                (p) =>
                  `<label><input type="checkbox" data-person="${p.person_id}" ${
                    selected.has(p.person_id) ? "checked" : ""
                  }/> ${escapeHtml(p.name)}</label>`
              )
              .join("") || "<em>Keine Personen gefunden</em>"
          }
        </div>
      </div>
      <div class="row">
        <label>Anzahl Tage</label>
        <input type="number" id="days" min="1" max="31" value="${this._config.days ?? 7}" />
      </div>
      <div class="row checks">
        ${["show_weekends", "show_location", "show_time", "show_shift_type", "show_description", "compact"]
          .map(
            (key) =>
              `<label><input type="checkbox" data-toggle="${key}" ${
                (this._config as Record<string, unknown>)[key] ? "checked" : ""
              }/> ${key}</label>`
          )
          .join("")}
      </div>
    `;

    this.shadowRoot.getElementById("title")!.addEventListener("change", (e) => {
      this._config = { ...this._config!, title: (e.target as HTMLInputElement).value };
      this._emit();
    });
    this.shadowRoot.getElementById("days")!.addEventListener("change", (e) => {
      this._config = { ...this._config!, days: parseInt((e.target as HTMLInputElement).value, 10) || 7 };
      this._emit();
    });
    this.shadowRoot.querySelectorAll<HTMLInputElement>("[data-person]").forEach((el) => {
      el.addEventListener("change", () => {
        const set = new Set(this._config!.persons || []);
        const id = el.getAttribute("data-person")!;
        if (el.checked) set.add(id);
        else set.delete(id);
        this._config = { ...this._config!, persons: Array.from(set) };
        this._emit();
      });
    });
    this.shadowRoot.querySelectorAll<HTMLInputElement>("[data-toggle]").forEach((el) => {
      el.addEventListener("change", () => {
        const key = el.getAttribute("data-toggle")!;
        this._config = { ...this._config!, [key]: el.checked };
        this._emit();
      });
    });
  }
}

customElements.define("shift-calendar-card", ShiftCalendarCard);
customElements.define("shift-calendar-card-editor", ShiftCalendarCardEditor);

(window as unknown as { customCards: unknown[] }).customCards =
  (window as unknown as { customCards: unknown[] }).customCards || [];
(window as unknown as { customCards: unknown[] }).customCards.push({
  type: "shift-calendar-card",
  name: "Shift Calendar Card",
  description: "Displays shift schedules for multiple persons imported from ICS sources.",
  preview: false,
  documentationURL: "https://github.com/JanFirlus/ha_schichtplan",
});

console.info(
  `%c SHIFT-CALENDAR-CARD %c v${CARD_VERSION}`,
  "color: white; background: #03a9f4; font-weight: 700;",
  "color: #03a9f4; background: white; font-weight: 700;"
);
