import { api } from "./api";

export type Lang = "hi" | "en";

/**
 * One voice channel for the call page.
 *
 * Every assistant line goes through `say`, which queues behind the line that is
 * already playing and resolves only when playback has *finished*. `stop` cuts
 * the current line and drops anything queued (used for barge-in, hang-up and
 * new calls). Server TTS is fetched as soon as a line is queued, so the next
 * line is usually ready the moment the previous one ends.
 */
export class Speaker {
  private generation = 0;
  private chain: Promise<void> = Promise.resolve();
  private audio: HTMLAudioElement | null = null;
  private cache = new Map<string, Promise<string | null>>();
  private active = 0;

  constructor(
    private useServerTts: () => boolean,
    private onSpeakingChange: (speaking: boolean) => void = () => {},
  ) {}

  say(text: string, lang: Lang): Promise<void> {
    const gen = this.generation;
    const clip = this.useServerTts() ? this.fetchClip(text, lang) : Promise.resolve(null);
    const run = this.chain.then(async () => {
      if (gen !== this.generation) return;
      this.setActive(+1);
      try {
        const src = await clip;
        if (gen !== this.generation) return;
        const played = src ? await this.playAudio(src, gen) : false;
        if (!played && gen === this.generation) await this.playBrowser(text, lang, gen);
      } finally {
        this.setActive(-1);
      }
    });
    this.chain = run.catch(() => undefined);
    return run;
  }

  /** Resolves once everything queued so far has finished playing. */
  idle(): Promise<void> {
    return this.chain;
  }

  stop() {
    this.generation += 1;
    this.chain = Promise.resolve();
    if (this.audio) {
      this.audio.pause();
      this.audio.dispatchEvent(new Event("ended"));
      this.audio = null;
    }
    if (typeof window !== "undefined" && window.speechSynthesis) window.speechSynthesis.cancel();
    this.active = 0;
    this.onSpeakingChange(false);
  }

  private setActive(delta: number) {
    this.active = Math.max(0, this.active + delta);
    this.onSpeakingChange(this.active > 0);
  }

  private fetchClip(text: string, lang: Lang): Promise<string | null> {
    const key = `${lang}:${text}`;
    const hit = this.cache.get(key);
    if (hit) return hit;
    const p = api
      .voiceTts({ text, language: lang })
      .then((tts) => (tts.ok && tts.audio_base64 ? `data:${tts.mime || "audio/wav"};base64,${tts.audio_base64}` : null))
      .catch(() => null);
    this.cache.set(key, p);
    p.then((v) => { if (!v) this.cache.delete(key); });
    if (this.cache.size > 60) this.cache.delete(this.cache.keys().next().value as string);
    return p;
  }

  private playAudio(src: string, gen: number): Promise<boolean> {
    return new Promise((resolve) => {
      const audio = new Audio(src);
      this.audio = audio;
      let settled = false;
      const done = (ok: boolean) => {
        if (settled) return;
        settled = true;
        clearTimeout(guard);
        if (this.audio === audio) this.audio = null;
        resolve(ok);
      };
      // Safety net if the browser never fires `ended`.
      let guard = setTimeout(() => done(true), 45_000);
      audio.onloadedmetadata = () => {
        if (Number.isFinite(audio.duration)) {
          clearTimeout(guard);
          guard = setTimeout(() => done(true), audio.duration * 1000 + 2_000);
        }
      };
      audio.onended = () => done(true);
      audio.onerror = () => done(false);
      if (gen !== this.generation) return done(true);
      audio.play().catch(() => done(false));
    });
  }

  private playBrowser(text: string, lang: Lang, gen: number): Promise<void> {
    return new Promise((resolve) => {
      if (typeof window === "undefined" || !window.speechSynthesis || gen !== this.generation) return resolve();
      const u = new SpeechSynthesisUtterance(text);
      u.lang = lang === "hi" ? "hi-IN" : "en-IN";
      const guard = setTimeout(resolve, Math.max(4_000, text.length * 110));
      u.onend = u.onerror = () => { clearTimeout(guard); resolve(); };
      window.speechSynthesis.speak(u);
    });
  }
}
