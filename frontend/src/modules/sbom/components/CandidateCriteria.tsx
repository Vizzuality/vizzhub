const CRITERIA: readonly { title: string; detail: string }[] = [
  {
    title: 'Unacceptable in any project and any use',
    detail:
      'The library itself does cryptography or security work and is wrong whatever the context. ' +
      'If the risk depends on how a project uses it, do not prohibit it.',
  },
  {
    title: 'Real risk',
    detail:
      'Deprecated for security reasons, broken algorithms, unpatched vulnerabilities, or abandoned ' +
      'and critical. A small finished library is not a risk.',
  },
  {
    title: 'A clear replacement',
    detail: 'If you cannot fill in the replacement, there is no rule to apply.',
  },
  {
    title: 'Projects can fix it',
    detail:
      'Not a transitive dependency of a healthy package. Dismiss it, or prohibit the parent instead.',
  },
];

export function CandidateCriteria(): JSX.Element {
  return (
    <details className="rounded-lg border bg-card">
      <summary className="cursor-pointer px-4 py-2 text-sm font-medium">
        When to approve a candidate
      </summary>
      <div className="space-y-2 px-4 pb-4 text-sm">
        <p className="text-muted-foreground">
          The prohibited list applies to every project, so approve only when all four hold:
        </p>
        <ol className="list-decimal space-y-1 pl-5">
          {CRITERIA.map((c) => (
            <li key={c.title}>
              <span className="font-medium">{c.title}.</span>{' '}
              <span className="text-muted-foreground">{c.detail}</span>
            </li>
          ))}
        </ol>
        <p className="text-muted-foreground">
          Dismiss everything else with a short note: it records that the candidate was reviewed.
        </p>
      </div>
    </details>
  );
}
