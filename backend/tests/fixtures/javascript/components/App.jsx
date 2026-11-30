// React fixture. Line numbers are asserted in tests.
import React, { useState } from "react";

const Badge = ({ count }) => <span className="badge">{count}</span>;

export default function App({ title }) {
  const [count, setCount] = useState(0);
  return (
    <div>
      <h1>{title}</h1>
      <Badge count={count} />
      <button onClick={() => setCount(count + 1)}>Add</button>
    </div>
  );
}

export class Legacy extends React.Component {
  render() {
    return <p>old</p>;
  }
}
