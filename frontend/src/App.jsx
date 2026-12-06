import { Routes, Route, Navigate } from "react-router-dom";
import { useEffect } from "react";
import Layout from "./components/Layout";
import Bacias from "./pages/Bacias";

function App() {
   // Apply orbee theme globally
   useEffect(() => {
      const savedTheme = localStorage.getItem("theme") || "orbee";
      document.documentElement.setAttribute("data-theme", savedTheme);
      localStorage.setItem("theme", savedTheme);
   }, []);

   return (
      <Layout>
         <Routes>
            <Route path="/" element={<Navigate to="/bacias" replace />} />
            <Route path="/bacias" element={<Bacias />} />
            {/* Site público inicial: qualquer rota antiga/desconhecida cai
                no portal de bacias (o 404.html do Pages preserva o SPA). */}
            <Route path="*" element={<Navigate to="/bacias" replace />} />
         </Routes>
      </Layout>
   );
}

export default App;
