// TSX fixture. Line numbers are asserted in tests.
import { useEffect, useState } from "react";

type Props = { label: string };

export function Widget({ label }: Props) {
  const [ready, setReady] = useState(false);
  useEffect(() => setReady(true), []);
  return <label>{ready ? label : "..."}</label>;
}
