import { Routes, Route, Navigate } from "react-router-dom";
import { useEffect } from "react";
import { AuthProvider } from "./components/contexts/AuthContext";
import Layout from "./components/Layout";
import Home from "./pages/Home";
import Profile from "./pages/Profile";
import AOIViewer from "./pages/AOIViewer";
import Bacias from "./pages/Bacias";
import ProtectedRoute from "./components/auth/ProtectedRoute";

function App() {
   // Apply orbee theme globally
   useEffect(() => {
      const savedTheme = localStorage.getItem("theme") || "orbee";
      document.documentElement.setAttribute("data-theme", savedTheme);
      localStorage.setItem("theme", savedTheme);
   }, []);

   return (
      <AuthProvider>
         <Layout>
            <Routes>
               <Route path="/" element={<Navigate to="/bacias" replace />} />
               <Route path="/sobre" element={<Home />} />

               <Route
                  path="/profile"
                  element={
                     <ProtectedRoute>
                        <Profile />
                     </ProtectedRoute>
                  }
               />
                <Route path="/aoi-viewer" element={<AOIViewer />} />
                <Route path="/bacias" element={<Bacias />} />
            </Routes>
         </Layout>
      </AuthProvider>
   );
}

export default App;
