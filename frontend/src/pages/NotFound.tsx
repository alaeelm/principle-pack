import { Link } from "react-router-dom";
import { usePageTitle } from "../components/ui";

export default function NotFound() {
  usePageTitle("Not found");
  return (
    <div className="panel">
      <h1>Page not found</h1>
      <p>There is nothing at this address. <Link to="/">Back to the start page</Link></p>
    </div>
  );
}
