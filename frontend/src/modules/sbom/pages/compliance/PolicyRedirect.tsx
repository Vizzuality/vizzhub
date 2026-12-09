import { Navigate, useLocation } from 'react-router-dom';

export default function PolicyRedirect(): JSX.Element {
  const location = useLocation();
  return <Navigate to={`/sbom/compliance${location.search}`} replace />;
}
