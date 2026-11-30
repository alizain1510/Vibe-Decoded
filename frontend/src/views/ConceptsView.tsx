import { useMemo, useState } from "react";
import type { Finding } from "../api";
import { ReferenceChip } from "../components/ReferenceChip";
import { useWorkspace } from "../state/workspace";
import "./ConceptsView.css";

type ConceptInfo = { label: string; definition: string };

// Plain-language definitions, written by hand (not generated), in display order per group.
const GROUPS: { kind: "structure" | "oop" | "algorithm" | "component"; title: string; empty: string; onlyIfFound?: boolean; concepts: Record<string, ConceptInfo> }[] = [
  {
    kind: "structure",
    title: "Data structures",
    empty: "No data structures are stored in variables or attributes in this project.",
    concepts: {
      dict: { label: "Dictionary", definition: "Maps keys to values, so a value is found by its key in one step." },
      list: { label: "List", definition: "An ordered collection you can grow, index, and loop over." },
      set: { label: "Set", definition: "Holds unique items and answers \"is this item here?\" quickly." },
      tuple: { label: "Tuple", definition: "A fixed group of values that cannot change after it is made." },
      deque: { label: "Deque", definition: "A double-ended queue that adds and removes items at either end quickly." },
      heap: { label: "Heap (priority queue)", definition: "A list kept in heap order by heapq, so the smallest item always comes out first." },
      defaultdict: { label: "defaultdict", definition: "A dictionary that creates a starting value for a key the first time it is used." },
      counter: { label: "Counter", definition: "A dictionary that counts how often each item appears." },
      queue: { label: "Queue", definition: "Hands items out in the order they were added, or by priority." },
      adjacency_graph: { label: "Graph (adjacency list)", definition: "Stores each node together with the nodes it connects to." },
      recursive_class: { label: "Tree or linked structure", definition: "A class whose objects point to other objects of the same class." },
      comprehension: { label: "Comprehension", definition: "Builds a list, set, dictionary, or generator in a single expression." },
      linked_list: { label: "Linked list", definition: "Each item points to the next one, so items are added or removed without moving the others." },
      tree: { label: "Tree", definition: "Each node points to its child nodes, such as left and right in a binary tree." },
    },
  },
  {
    kind: "oop",
    title: "Object-oriented concepts",
    empty: "No classes relate to each other here: there is no inheritance, composition, or abstraction.",
    concepts: {
      inheritance: { label: "Inheritance", definition: "A class reuses another class's attributes and methods and can extend them." },
      overriding: { label: "Method overriding", definition: "A subclass replaces an inherited method with its own version." },
      polymorphism: { label: "Polymorphism", definition: "Different classes answer the same method call in their own way." },
      abstraction: { label: "Abstraction", definition: "An abstract class says what subclasses must do without saying how." },
      encapsulation: { label: "Encapsulation", definition: "Internal details stay private (private members, or underscore names in Python) and are reached through methods or properties." },
      composition: { label: "Composition", definition: "A class is built from objects of other classes: it has one, rather than is one." },
    },
  },
  {
    kind: "algorithm",
    title: "Algorithms and patterns",
    empty: "No recursion, sorting, searching, or other patterns were detected.",
    concepts: {
      recursion: { label: "Recursion", definition: "A function solves a problem by calling itself on a smaller part of it." },
      memoization: { label: "Memoization", definition: "Earlier results are stored so repeated work is skipped." },
      sorting: { label: "Sorting", definition: "Items are put in order with a library sort, such as sorted(), list.sort(), or std::sort." },
      searching: { label: "Binary search", definition: "Finds an item in sorted data by halving the search range each step." },
      generator: { label: "Generator", definition: "Produces values one at a time with yield instead of building a whole list." },
      decorator: { label: "Decorator", definition: "Wraps a function or class to add behavior without changing its code." },
      context_manager: { label: "Context manager", definition: "Sets something up and always cleans it up afterwards, using with." },
      async: { label: "Async and await", definition: "Waits for slow work, such as network calls, without blocking the program." },
      promise: { label: "Promises", definition: "A value that arrives later; .then() or await reads it when it is ready." },
      manual_memory: { label: "Manual memory management", definition: "Memory is reserved with malloc or new and must be released with free or delete, or it leaks." },
      template: { label: "Templates (generic code)", definition: "One definition works for many types; the compiler fills in the type where it is used." },
    },
  },
  {
    kind: "component",
    title: "Components",
    empty: "No user interface components were found.",
    onlyIfFound: true,
    concepts: {
      function_component: { label: "React function component", definition: "A function that returns JSX describing part of the page." },
      class_component: { label: "React class component", definition: "A class extending React.Component whose render() returns JSX." },
    },
  },
];

const VISIBLE = 6;

function Occurrence({ f }: { f: Finding }) {
  const d = f.details;
  const subjectIsCode = f.kind === "structure" && d.concept !== "comprehension";
  return (
    <li className="concept__use">
      <div className="concept__use-line">
        <ReferenceChip file={f.file} start={f.start_line} end={f.end_line} />
        {subjectIsCode ? <code>{f.name}</code> : <span className="concept__subject">{f.name}</span>}
        {d.owner && <span className="concept__meta">in {d.owner}</span>}
        {d.role && <span className="concept__role">used as {/^[aeiou]/i.test(d.role) ? "an" : "a"} {d.role}</span>}
      </div>
      <p className="concept__evidence">{d.evidence}</p>
    </li>
  );
}

function Concept({ id, info, uses }: { id: string; info: ConceptInfo; uses: Finding[] }) {
  const [all, setAll] = useState(false);
  const shown = all ? uses : uses.slice(0, VISIBLE);
  return (
    <article className="concept" aria-labelledby={`concept-${id}`}>
      <h4 className="concept__name" id={`concept-${id}`}>
        {info.label} <span className="concept__count">{uses.length}</span>
      </h4>
      <p className="concept__definition">{info.definition}</p>
      <ul className="concept__uses">
        {shown.map((f) => (
          <Occurrence key={f.id} f={f} />
        ))}
      </ul>
      {uses.length > VISIBLE && (
        <button type="button" className="link-button concept__more" onClick={() => setAll((v) => !v)}>
          {all ? `Show the first ${VISIBLE}` : `Show all ${uses.length} uses`}
        </button>
      )}
    </article>
  );
}

export function ConceptsView() {
  const { findings, summary } = useWorkspace();
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());

  const byKind = useMemo(() => {
    const map = new Map<string, Map<string, Finding[]>>();
    for (const f of findings) {
      if (f.kind !== "structure" && f.kind !== "oop" && f.kind !== "algorithm" && f.kind !== "component") continue;
      const concepts = map.get(f.kind) ?? new Map<string, Finding[]>();
      const list = concepts.get(f.details.concept) ?? [];
      list.push(f);
      concepts.set(f.details.concept, list);
      map.set(f.kind, concepts);
    }
    return map;
  }, [findings]);

  const roles = Object.entries(summary?.summary.structure_roles ?? {});

  return (
    <div className="view concepts">
      <h2 className="view__heading">Concepts</h2>
      <p className="view__lede concepts__lede">
        Every concept below was found by static analysis. Each line reference opens the exact code.
      </p>
      {GROUPS.map((group) => {
        const concepts = byKind.get(group.kind) ?? new Map<string, Finding[]>();
        const total = [...concepts.values()].reduce((n, l) => n + l.length, 0);
        if (group.onlyIfFound && total === 0) return null;
        const isCollapsed = collapsed.has(group.kind);
        const ordered = Object.entries(group.concepts).filter(([id]) => concepts.has(id));
        const unknown = [...concepts.keys()].filter((id) => !(id in group.concepts));
        return (
          <section key={group.kind} className="concepts__group" aria-labelledby={`group-${group.kind}`}>
            <h3 className="concepts__group-heading" id={`group-${group.kind}`}>
              <button
                type="button"
                className="concepts__toggle"
                aria-expanded={!isCollapsed}
                aria-controls={`group-body-${group.kind}`}
                onClick={() =>
                  setCollapsed((prev) => {
                    const next = new Set(prev);
                    if (next.has(group.kind)) next.delete(group.kind);
                    else next.add(group.kind);
                    return next;
                  })
                }
              >
                <span>{group.title}</span>
                <span className="concepts__group-count">{total === 1 ? "1 use" : `${total} uses`}</span>
                <span className="concepts__toggle-hint">{isCollapsed ? "Show" : "Hide"}</span>
              </button>
            </h3>
            {!isCollapsed && (
              <div id={`group-body-${group.kind}`}>
                {group.kind === "structure" && roles.length > 0 && (
                  <p className="concepts__roles">
                    Roles found: {roles.map(([role, n]) => `${role} (${n})`).join(", ")}
                  </p>
                )}
                {total === 0 && <p className="view__empty">{group.empty}</p>}
                {ordered.map(([id, info]) => (
                  <Concept key={id} id={id} info={info} uses={concepts.get(id)!} />
                ))}
                {unknown.map((id) => (
                  <Concept key={id} id={id} info={{ label: id, definition: "" }} uses={concepts.get(id)!} />
                ))}
              </div>
            )}
          </section>
        );
      })}
    </div>
  );
}
