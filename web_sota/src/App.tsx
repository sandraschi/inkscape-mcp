import { AnimatePresence, motion } from "framer-motion";
import {
  Navigate,
  Route,
  BrowserRouter as Router,
  Routes,
  useLocation,
} from "react-router-dom";
import { AppLayout } from "@/components/layout/app-layout";
import { Actions } from "@/pages/actions";
import { AgentTools } from "@/pages/agent-tools";
import { AnimationStudio } from "@/pages/animation";
import { ApiDocs } from "@/pages/api-docs";
import { AppsPage as Apps } from "@/pages/apps";
import { Chat } from "@/pages/chat";
import { Dashboard } from "@/pages/dashboard";
import { Depot } from "@/pages/depot";
import { Help } from "@/pages/help";
import { LayerManager } from "@/pages/layers";
import Logs from "@/pages/logs";
import { ProjectDetail } from "@/pages/project-detail";
import { Projects } from "@/pages/projects";
import { Settings } from "@/pages/settings";
import { Skills } from "@/pages/skills";
import { Status } from "@/pages/status";
import { SvgStudio } from "@/pages/svg-studio";

function AnimatedRoutes() {
  const location = useLocation();
  return (
    <AnimatePresence mode="wait">
      <motion.div
        key={location.pathname}
        initial={{ opacity: 0, y: 8 }}
        animate={{ opacity: 1, y: 0 }}
        exit={{ opacity: 0, y: -8 }}
        transition={{ duration: 0.15 }}
      >
        <Routes location={location}>
          <Route path="/" element={<Dashboard />} />
          <Route path="/status" element={<Status />} />
          <Route path="/help" element={<Help />} />
          <Route path="/agent-tools" element={<AgentTools />} />
          <Route path="/svg-studio" element={<SvgStudio />} />
          <Route path="/actions" element={<Actions />} />
          <Route path="/animation" element={<AnimationStudio />} />
          <Route path="/layers" element={<LayerManager />} />
          <Route path="/projects" element={<Projects />} />
          <Route path="/projects/:id" element={<ProjectDetail />} />
          <Route path="/depot" element={<Depot />} />
          <Route path="/logs" element={<Logs />} />
          <Route path="/chat" element={<Chat />} />
          <Route path="/api-docs" element={<ApiDocs />} />
          <Route path="/skills" element={<Skills />} />
          <Route path="/apps" element={<Apps />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </motion.div>
    </AnimatePresence>
  );
}

function App() {
  return (
    <Router>
      <AppLayout>
        <AnimatedRoutes />
      </AppLayout>
    </Router>
  );
}

export default App;
