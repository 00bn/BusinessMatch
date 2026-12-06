import { Navigate, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import CompaniesList from "./pages/CompaniesList";
import CompanyProfile from "./pages/CompanyProfile";
import Recommendations from "./pages/Recommendations";

export default function App() {
  return (
    <Layout>
      <Routes>
        <Route path="/" element={<Navigate to="/companies" replace />} />
        <Route path="/companies" element={<CompaniesList />} />
        <Route path="/companies/:companyId" element={<CompanyProfile />} />
        <Route path="/companies/:companyId/recommendations" element={<Recommendations />} />
      </Routes>
    </Layout>
  );
}
