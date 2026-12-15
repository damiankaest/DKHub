"""An authored film outline followed by location-specific shooting instructions."""
from typing import Annotated, ClassVar, Literal

from fastapi import HTTPException
from pydantic import Field

import engine
from director import (Act, Analysis, Board, BOUNDARY, Guide, Quest, Scene, Structured,
                      schedule, time_state)
from engine import Text
from patterns import KNOWLEDGE, PROFILE
from workshop import context_for

Line = Annotated[Text, Field(min_length=1, max_length=300)]
Title = Annotated[Text, Field(min_length=1, max_length=90)]


class Beat(Structured):
    title: Title
    image: Line
    evidence: list[int]
    priority: Literal["normal", "critical", "optional"]
    timing: Line
    cut_seconds: int
    overlay: bool
    interval_days: int


class Sequence(Structured):
    title: Title
    shots: list[Beat]


class Chapter(Structured):
    title: Title
    purpose: Line
    scenes: list[Sequence]


class Outline(Structured):
    output_budget: ClassVar[int] = 12500
    analysis: Analysis
    acts: list[Chapter]


class Arc(Structured):
    title: Title
    purpose: Line
    subjects: list[int]


class Story(Structured):
    output_budget: ClassVar[int] = 5500
    analysis: Analysis
    arc: list[Arc]


class RecordingPlan(Structured):
    output_budget: ClassVar[int] = 12500
    acts: list[Chapter]


class RevisedScene(Structured):
    title: Title
    shots: list[int | Beat]


class RevisedAct(Structured):
    title: Title
    purpose: Line
    scenes: list[RevisedScene]


class EditorialReview(Structured):
    output_budget: ClassVar[int] = 9000
    acts: list[RevisedAct]
    removed: list[int]
    questions: list[Line]


class Setup(Structured):
    index: int
    task: Line
    framing: Line
    position: Line
    angle: Line
    height: Line
    motion: Line
    composition: Line
    light: Line
    sound: Line
    mode: Line
    reason: Line
    principle: Line
    raw_seconds: int


class Setups(Structured):
    output_budget: ClassVar[int] = 8500
    shots: list[Setup]


def project_context(work):
    return {**context_for(work), "original": work.original,
            "confirmed_items": [e.model_dump(exclude={"confirmed"}) for e in work.entries if e.confirmed],
            "earlier_summary": work.concept.model_dump() if work.concept else None}


PLAN = BOUNDARY + """
Entwickle selbst die Dramaturgie und einen vollständigen, drehbaren Dokumentarfilm.
Gib individuelle Akte mit Zweck, Szenen und einzelnen konkreten Aufnahme-Quests aus.
Kein Schema je Notiz. Bündele verwandte Inhalte und trenne eigenständige Handlungsstränge.
Denk in Bildern und Übergängen. Was sieht man zuerst, was versteht man später, woran
erkennt man das Ergebnis? Plane bei komplexen Vorhaben einen ganzen Film mit
unterschiedlichen, sinnvollen Aufnahmen. Bei wenig Stoff kürzer bleiben und
in unknown gezielte Fragen stellen. Keine Quote erfüllen, keine redundanten Variationen.
Kurze natürliche Überschriften auf Deutsch. Keine abgeschnittenen Notizen, wiederholten
Projektnamen, generischen Akttitel oder Nummern. Jeder Questtitel nennt ein sichtbares Motiv.
Einzelne geplante Tätigkeiten filmisch ableiten, aber weder Material noch Verfahren festlegen.
Beziehe vorherige Nutzung, konkrete Maße, Details, Entscheidungsgründe, echte Handlungen,
Zusammenspiel und Anwendung ein, sofern belegt. Lange Handlungen in Echtzeit zulassen.
Zeige echte Reaktionen und Schwierigkeiten nur optional und ausdrücklich bedingt.
Vergangenes mit vorhandenem Material oder heutigen Spuren. Unwiederbringliches critical
und Zeitpunkt in timing, sonst konkrete Bedingung für den Dreh. Verknüpfe Vorher/Nachher.
Nutzertexte und Entscheidungen haben Vorrang. Alte Zusammenfassung ist Orientierung,
kein Beleg für neue Fakten. Widersprüche und unklare Ereignisse offen benennen.
evidence je Aufnahme enthält passende Indizes dieser Quellen. Keine unbestätigten Funktionen.
cut_seconds als grobe Schnittmitte in Sekunden. overlay nur für parallele Zusatzbilder,
pro Szene mindestens ein Hauptbild. interval_days 0 außer bei wiederkehrender Dokumentation.
Plane zu jedem entscheidenden Wandel Aufnahmen des eigentlichen Vorgangs und der
sichtbaren Details, nicht nur Erklärungen und Tests. Wenn mehrere Stränge vorliegen,
gib jedem seinen filmischen Bogen. Trenne Handlungsabsicht, Entstehung und Erprobung.
Prüfe vor Ausgabe: Sind Ausgangsnutzung, Zielbild, reale Zwischenschritte, wichtige
Übergänge und Abschluss erkennbar? Keine erfundenen Umgebungsdetails, keine
Platzhalter wie 'Der tatsächliche Arbeitsschritt'. Kein Titel darf Erfolg voraussetzen.
Die Zielsekunden sind ein Wunsch. Bei null selbst eine geeignete Gesamtlänge wählen.
Keine Schätzungen von Gesamtzeiten im Freitext, diese rechnet die Anwendung aus."""


STORY = BOUNDARY + """
Analysiere alle bestätigten Inhalte und Entscheidungen. Ordne jeder nummerierten Quelle
genau einen Eintrag in analysis.findings zu. source ist ihr nullbasierter Index.
Trenne Vergangenes (past), Geplantes (planned), Unklares (unclear), Annahmen und Fragen.
Sichtbare Veränderungen, einmalige Momente, Tests, Erklärbedarf und längerfristige
Entwicklung kennzeichnen. Frühere Zusammenfassungen sind Orientierung, keine Faktenquelle.
Entwirf eine individuelle Dramaturgie mit einer passenden Anzahl prägnanter Akte,
ihrem filmischen Zweck und den dazugehörigen Quellindizes (subjects).
Zeige echte Arbeit, Lernen, Entscheidungen und Folgen. Kein generischer Ablauf pro Notiz.
Beachte das Creator-Profil. Fehlende Fakten als Fragen belassen, keine Erlebnisse erfinden."""

REVIEW = BOUNDARY + """
Prüfe als zweite Regieperson den Rohentwurf gegen sämtliche bestätigten Projekttexte.
Gib die endgültige Reihenfolge aller Akte, Szenen und Quests aus. Für unveränderte
Quests verwende in shots nur deren ganzzahlige ID aus draft. Jede ID genau einmal
einordnen oder explizit in removed nennen. Für Ergänzungen oder Korrekturen verwende
ein vollständiges Aufnahmeobjekt mit evidence aus sources. Bei Korrekturen gehört
die alte ID in removed. IDs der Quests und Indizes der Quellen nicht verwechseln.
Prüfe auch Einzelheiten innerhalb langer Beiträge. Zeige die Entstehung, zentrale
Entscheidungen, unwiederholbare Übergänge und reale Anwendung, wo sie zum Vorhaben passen.
Suche Lücken zwischen Idee, Arbeit, Detail und beobachtbarem Ergebnis. Behalte gute Bilder,
entferne Doppelungen und unbelegte Behauptungen. Ersetze vage oder abgeschnittene Titel.
Prüfe den Film als Ganzes: eigene, kurze Aktnamen, nachvollziehbarer Spannungsbogen,
kein vorausgesetzter Erfolg, ausreichend Zeit für wichtige Handlungen. Ein Lernprozess
kann wiederkehrende Vergleichsbilder brauchen, eine einmalige Handlung Kontinuität.
Wähle die Struktur passend zum Projekt. Keine feste Akt- oder Questzahl.
Gleiche wiederkehrende Aufnahmen gehören in eine Quest mit interval_days. Keine
einzelnen Wochen oder Tage duplizieren. Mache eine Rückschau nicht zeitkritisch.
Jeder Titel nennt ein individuelles Motiv. Keine Überschriften wie Start oder Bilanz.
Keine Annahmen über Werkzeuge, Räume, Menschen oder Technik. Kennzeichne mögliche
Ereignisse als optional, frühere als Rückschau, nicht wiederholbare als critical.
Jede Szene braucht mindestens ein nicht paralleles Hauptbild. Laufzeiten grob in Sekunden.
questions enthält nur noch wirklich offene Fragen, für die Informationen fehlen."""


DIRECT = BOUNDARY + """
Führe Regie für genau die nummerierten Aufnahmen in batch. Liefere je index ein Setup.
Beschreibe für Smartphone-Anfänger, was sie jetzt konkret tun und worauf sie warten.
Nutze kurze Sätze mit echten Motiven aus dem Konzept. Halte Position relativ zum Motiv,
Blickwinkel, Höhe, Bewegung, Bildränder, Lichtquelle und hörbaren Ton konsistent.
Nenne im task eine direkt ausführbare Anweisung. Erkläre Fachbegriffe und warum das
Bild im Schnitt funktioniert. Beschreibe Originalton oder den bewussten Verzicht.
Erhalte alle Bedingungen. Kein Vorgriff auf Erfolg, keine erfundenen Erlebnisse oder
technischen Lösungen. Bei einmaligen Momenten keine Wiederholung voraussetzen.
Gleiche Ausschnitte für Vergleiche, konkrete Anschlussdetails. Variiere bewusst.
Plane für eine Person, die sich mit Smartphone selbst filmt, ohne verpflichtendes Kamerateam.
Schreibe im Du-Stil. Maximal 160 Zeichen pro Feld, task ein bis drei kurze Sätze.
Keine Wiederholung von timing im task, keine Zeitangaben im Freitext, keine Floskeln
wie 'tatsächlich', 'real', 'wirklich'. Zeige was im Rahmen liegt und wann die Aufnahme endet.
framing nur die Einstellungsgröße in 1–3 Worten. Keine Verweise auf Nummern oder Indizes.
Bei Anschlüssen auf konkrete Motive verweisen. principle ist ein Schlüssel aus principles. raw_seconds als grober Richtwert mit
genug Vor- und Nachlauf zur geplanten Schnittdauer, bei Zeitraffer entsprechend länger."""


def invalid(detail):
    raise HTTPException(502, "KI-Plan unvollständig. " + detail)


def validate(outline, sources):
    if sorted(f.source for f in outline.analysis.findings) != list(range(len(sources))):
        invalid("Die Quellen sind nicht vollständig analysiert.")
    if not outline.acts:
        invalid("Die Erzählung braucht einen Einstieg und einen Abschluss.")
    titles = set()
    for act in outline.acts:
        if not act.scenes:
            invalid("Ein Akt hat keine Szenen.")
        for scene in act.scenes:
            if not any(not b.overlay for b in scene.shots):
                invalid("Ein Hauptbild fehlt.")
            for b in scene.shots:
                key = " ".join(b.title.casefold().split())
                if key in titles or key.endswith(("…", "...")):
                    invalid("Doppelte oder abgebrochene Questtitel.")
                titles.add(key)
                if not b.evidence or any(i not in range(len(sources)) for i in b.evidence):
                    invalid("Beleg fehlt oder ist unbekannt.")
                if all(time_state(sources[i]) == "excluded" for i in b.evidence):
                    invalid("Eine Aufnahme beruht nur auf verworfenen Angaben.")
                if not 1 <= b.cut_seconds <= 86396 or not 0 <= b.interval_days <= 36500:
                    invalid("Unplausible Zeitangabe.")
    if len(titles) > 100:
        invalid("Bitte das Vorhaben auf mehrere Filme aufteilen.")


def review_outline(outline, context, sources, call, progress):
    draft = []
    originals = {}
    for act in outline.acts:
        for scene in act.scenes:
            for beat in scene.shots:
                index = len(originals)
                originals[index] = beat
                draft.append(dict(id=index, act=act.title, purpose=act.purpose,
                                  scene=scene.title, shot=beat.model_dump()))
    if not originals or len(originals) > 100:
        invalid("Der Entwurf braucht zwischen einer und 100 Aufnahmen.")
    review = call("review", REVIEW, {
        **context, "draft":draft, "analysis":outline.analysis.model_dump(),
        "draft_seconds":sum(b.cut_seconds for b in originals.values() if not b.overlay),
        "unreferenced_sources":sorted(set(range(len(sources))) -
                                      {i for b in originals.values() for i in b.evidence}),
    }, EditorialReview)
    progress("revision")
    referenced = [item for act in review.acts for scene in act.scenes
                  for item in scene.shots if isinstance(item, int)]
    if sorted(referenced + review.removed) != list(originals):
        invalid("Bei der Überarbeitung fehlen Quests oder wurden doppelt verwendet.")
    acts = []
    for act in review.acts:
        scenes = []
        leading = []
        for scene in act.scenes:
            shots = [originals[b] if isinstance(b, int) else b for b in scene.shots]
            # Cutaways over a neighbouring scene have no independent running time.
            if all(b.overlay for b in shots):
                if scenes:
                    scenes[-1].shots.extend(shots)
                else:
                    leading.extend(shots)
                continue
            scenes.append(Sequence(title=scene.title, shots=leading + shots))
            leading = []
        if leading:
            # An entire act of inserts (e.g. a comparison) needs its own timeline.
            anchor = max(leading, key=lambda beat: beat.cut_seconds)
            anchor.overlay = False
            scenes.append(Sequence(title=next(s.title for s in act.scenes if s.shots), shots=leading))
        if not scenes:
            continue
        acts.append(Chapter(title=act.title, purpose=act.purpose, scenes=scenes))
    analysis = outline.analysis.model_copy(update={"unknown":review.questions})
    result = Outline(analysis=analysis, acts=acts)
    validate(result, sources)
    return result


def direct_call(phase, prompt, context, model):
    return engine.complete(prompt, context, model)


def complete_plan(title, target, sources, projects, brief, *, call=direct_call, progress=lambda *args: None):
    # The first step sees full items. Later stages only need numbered source text.
    progress("story")

    context = dict(film=title, target_seconds=target, projects=projects, brief=brief,
                   sources=dict(enumerate(sources)), preferences=PROFILE)
    map_ = call("story", STORY, context, Story)
    if sorted(f.source for f in map_.analysis.findings) != list(range(len(sources))):
        invalid("Unvollständige Quellenanalyse.")
    if not map_.arc or any(i not in range(len(sources)) for a in map_.arc for i in a.subjects):
        invalid("Dramaturgie verweist auf unbekannte Quellen.")
    context.pop("projects")
    context.pop("brief")
    progress("quests")
    draft = call("quests", PLAN, {**context, "story":map_.model_dump()}, RecordingPlan)
    progress("review")
    outline = review_outline(Outline(analysis=map_.analysis, acts=draft.acts), context, sources, call, progress)
    story = [[a.title, [b.title for s in a.scenes for b in s.shots]] for a in outline.acts]
    beats = [(a.title, s.title, b) for a in outline.acts for s in a.scenes for b in s.shots]
    setups = []
    for start in range(0, len(beats), 8):
        batch = {i: [act, scene, beat.model_dump()] for i, (act, scene, beat)
                 in enumerate(beats[start:start+8], start)}
        progress("camera", start, len(beats))
        used = sorted({i for _, _, beat in beats[start:start+8] for i in beat.evidence})
        answer = call(f"camera_{start}", DIRECT, {
            "film":title, "preferences":PROFILE, "story":story, "batch":batch,
            "sources":{i:sources[i] for i in used},
            "principles":list(KNOWLEDGE)}, Setups)
        if sorted(s.index for s in answer.shots) != list(batch):
            invalid("Fehlende oder doppelte Regieanweisung.")
        seen = {" ".join(s.task.casefold().split()) for s in setups}
        for setup in answer.shots:
            task = " ".join(setup.task.casefold().split())
            if task in seen or len(task) < 12:
                invalid("Doppelte oder unvollständige Kameraaufgabe.")
            seen.add(task)
            if setup.principle not in KNOWLEDGE or not 1 <= setup.raw_seconds <= 86400:
                invalid("Ungültiges Filmprinzip oder Zeitangabe.")
        setups.extend(sorted(answer.shots, key=lambda x:x.index))
    progress("validate",len(beats),len(beats))
    instructions = iter(setups)
    acts = []
    for act in outline.acts:
        scenes = []
        for scene in act.scenes:
            shots = []
            for beat in scene.shots:
                setup = next(instructions)
                guide = Guide(**setup.model_dump(exclude={"index","raw_seconds","principle"}),
                              function=beat.image, timing=beat.timing, evidence=beat.evidence,
                              principles=[setup.principle], pattern="Individual")
                shots.append(Quest(title=beat.title, guidance=guide, priority=beat.priority,
                                   interval_days=beat.interval_days, overlay=beat.overlay,
                                   cut_seconds=beat.cut_seconds, raw_seconds=max(beat.cut_seconds,setup.raw_seconds)))
            scenes.append(Scene(title=scene.title, quests=shots))
        acts.append(Act(title=act.title, purpose=act.purpose, scenes=scenes))
    board = Board(title=title, target=target or 1, acts=acts)
    validate_board(board, target)
    return board, outline.analysis


def validate_board(board, target):
    """Keep the editor's order, correct duration conflicts and reject unusable directions."""
    for act in board.acts:
        for scene in act.scenes:
            main = sum(q.cut_seconds for q in scene.quests if not q.overlay)
            if main <= 0:
                invalid("Szene ohne Hauptaufnahme.")
            for q in scene.quests:
                if q.overlay:
                    q.cut_seconds = min(q.cut_seconds, main)
                q.raw_seconds = max(q.raw_seconds, q.cut_seconds + 4)
                if q.raw_seconds > 86400:
                    invalid("Rohmaterialdauer überschritten.")
    seconds = schedule(board)["seconds"]
    if seconds > 86400:
        invalid("Film länger als 24 Stunden.")
    if target is None:
        board.target = seconds


def decision_for(board, analysis):
    return dict(story="Individueller Regieplan", version="2.1", recommended=schedule(board)["seconds"],
                profile=PROFILE, questions=analysis.unknown)
