import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Shield, Eye, AlertTriangle, FileBarChart2, Users, Smartphone, Zap, Moon, Sun,
  ChevronRight, Brain, AlertOctagon, HelpCircle, ArrowRight, Star, CheckCircle2
} from 'lucide-react';
import { useApp } from '../context/AppContext';
import { motion, AnimatePresence } from 'framer-motion';

export default function LandingPage() {
  const { darkMode, setDarkMode } = useApp();
  const navigate = useNavigate();
  const [activeFaq, setActiveFaq] = useState(null);

  // Statistics counters state
  const [studentsCount, setStudentsCount] = useState(0);
  const [institutionsCount, setInstitutionsCount] = useState(0);
  const [accuracyCount, setAccuracyCount] = useState(0);

  useEffect(() => {
    // Simple counter animation on mount
    const interval = setInterval(() => {
      setStudentsCount(prev => (prev < 5000 ? Math.min(prev + 125, 5000) : 5000));
      setInstitutionsCount(prev => (prev < 250 ? Math.min(prev + 8, 250) : 250));
      setAccuracyCount(prev => (prev < 99 ? Math.min(prev + 3, 99) : 99));
    }, 40);

    return () => clearInterval(interval);
  }, []);

  const features = [
    { icon: <Eye className="w-6 h-6 text-blue-400" />, title: "Face Detection", desc: "Recognizes the candidate and verifies presence continuously." },
    { icon: <Brain className="w-6 h-6 text-purple-400" />, title: "Eye Tracking", desc: "Monitors gaze vector and registers horizontal iris lookaways." },
    { icon: <Zap className="w-6 h-6 text-yellow-400" />, title: "Head Pose Detection", desc: "Identifies head rotations and checks if the student looks off-screen." },
    { icon: <Smartphone className="w-6 h-6 text-pink-400" />, title: "Mobile Phone Detection", desc: "YOLOv8 scans for smart devices, tablets, and e-readers." },
    { icon: <Users className="w-6 h-6 text-teal-400" />, title: "Multiple Person Detection", desc: "Flags secondary person appearances in real-time feeds." },
    { icon: <AlertOctagon className="w-6 h-6 text-red-400" />, title: "Live Monitoring", desc: "Streams verification metrics directly onto active invigilator logs." },
    { icon: <AlertTriangle className="w-6 h-6 text-amber-400" />, title: "Auto Warning System", desc: "Sends custom alerts to candidates on minor integrity anomalies." },
    { icon: <Shield className="w-6 h-6 text-indigo-400" />, title: "AI Cheat Detection", desc: "Combines face mesh heuristics and object scores to grade honesty." },
    { icon: <FileBarChart2 className="w-6 h-6 text-emerald-400" />, title: "Exam Reports", desc: "Generates download-ready PDF audits with screenshot telemetry." },
  ];

  const workflowSteps = [
    { label: "Student Login", desc: "Enter student portal via credentials or passwordless OTP verification." },
    { label: "Identity Verification", desc: "AI takes verification snapshot to check against registered database profile." },
    { label: "Camera Permission", desc: "Performs browser media capability tests for webcam, mic, and screen focus." },
    { label: "Live AI Monitoring", desc: "System locks screen focus, runs YOLOv8 and face mesh checks recursively." },
    { label: "Violation Detection", desc: "Logs suspicious tab switching, copy-pasting, gaze drifts, or secondary devices." },
    { label: "Generate Report", desc: "Consolidates integrity violation frames and telemetry records into audit trail." },
    { label: "Exam Submission", desc: "Saves completed MCQ/coding solutions and releases environment lock." }
  ];

  const techStack = [
    { name: "React", desc: "Frontend UI", color: "text-sky-400" },
    { name: "Python", desc: "Inference Server", color: "text-yellow-500" },
    { name: "Flask", desc: "Rest API Core", color: "text-emerald-400" },
    { name: "MySQL", desc: "Database Storage", color: "text-blue-500" },
    { name: "OpenCV", desc: "Frame Processing", color: "text-rose-500" },
    { name: "TensorFlow", desc: "Biometrics Model", color: "text-orange-500" },
    { name: "YOLOv8", desc: "Object Detection", color: "text-purple-400" },
    { name: "MediaPipe", desc: "Iris Face Mesh", color: "text-pink-500" }
  ];

  const testimonials = [
    { name: "Prof. Arthur Pendelton", role: "Dean of CS, Stanford Institute", text: "Integrity scores fell perfectly in place. We proctored over 3,000 final exams this term with zero server delays.", rating: 5 },
    { name: "Marcus Vane", role: "Exam Coordinator, EdTech Global", text: "The split-screen monitoring dashboard is extremely premium. Invigilator load was cut down by 80%.", rating: 5 },
    { name: "Sophia Reynolds", role: "Registrar, Metro State University", text: "Tamper-proof PDF export with face mismatch captures is invaluable. It saved us countless hours of disputes.", rating: 5 }
  ];

  const faqs = [
    { q: "How does the eye-gaze and head pose tracking work?", a: "Using MediaPipe face mesh landmarks, we map eye iris positions and face angles in real-time. If the student looks away from the screen boundaries for more than 4 seconds, a warning is logged." },
    { q: "What happens if my internet connection fluctuates during the exam?", a: "Our student portal saves all answers locally in browser storage immediately. When connection returns, it syncs with the Flask API seamlessly. The admin panel logs connectivity details." },
    { q: "Is the system mobile-friendly?", a: "Yes, the landing page and admin panels are fully responsive. However, students are required to take exams on a desktop/laptop browser to enable appropriate proctoring permissions." },
    { q: "What constitutes a critical suspension warning?", a: "Major violations like mobile phone detection, secondary person presence, or opening inspect element window trigger high severity points. Reaching 80% suspicion score flags the exam attempt." }
  ];

  const handleStartExam = () => {
    localStorage.setItem('proctor_login_role', 'student');
    navigate('/login');
  };

  const handleAdminLogin = () => {
    localStorage.setItem('proctor_login_role', 'admin');
    navigate('/login');
  };

  return (
    <div className={`min-h-screen transition-colors duration-300 ${darkMode ? 'dark bg-darkBg text-white' : 'bg-gray-50 text-gray-800'}`}>
      
      {/* Glow Effects */}
      <div className="absolute top-0 left-0 w-full h-[800px] pointer-events-none overflow-hidden z-0">
        <div className="absolute top-[-20%] left-[-10%] w-[600px] h-[600px] bg-brandBlue/15 rounded-full filter blur-[150px]"></div>
        <div className="absolute top-[40%] right-[-10%] w-[500px] h-[500px] bg-brandPurple/10 rounded-full filter blur-[120px]"></div>
      </div>

      {/* Navbar */}
      <header className="relative z-10 max-w-7xl mx-auto px-6 py-5 flex items-center justify-between border-b border-gray-200 dark:border-darkBorder/40">
        <div className="flex items-center space-x-3">
          <Zap className="w-6 h-6 text-brandBlue animate-pulse" />
          <span className="font-extrabold text-2xl tracking-tight bg-gradient-to-r from-brandBlue via-violet-400 to-brandPurple bg-clip-text text-transparent">
            AegisProctor
          </span>
        </div>
        
        <div className="flex items-center space-x-5">
          <button 
            onClick={() => setDarkMode(!darkMode)}
            className="p-2.5 rounded-xl bg-gray-200/50 dark:bg-darkCard hover:opacity-85 transition-all border border-transparent dark:border-darkBorder/40"
            aria-label="Toggle Theme"
          >
            {darkMode ? <Sun className="w-4 h-4 text-amber-400" /> : <Moon className="w-4 h-4 text-indigo-700" />}
          </button>
          
          <button 
            onClick={handleAdminLogin}
            className="text-sm font-bold text-slate-400 hover:text-white transition-colors"
          >
            Admin Panel
          </button>
          
          <button 
            onClick={handleStartExam}
            className="px-5 py-2.5 text-sm font-bold text-white bg-gradient-to-r from-brandBlue to-brandPurple rounded-xl shadow-lg shadow-brandBlue/20 hover:shadow-brandBlue/35 hover:scale-[1.02] active:scale-[0.98] transition-all"
          >
            Portal Login
          </button>
        </div>
      </header>

      {/* Hero Section */}
      <section className="relative z-10 max-w-7xl mx-auto px-6 pt-24 pb-16 text-center">
        <motion.div
          initial={{ opacity: 0, y: 30 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.7 }}
          className="space-y-6"
        >
          <span className="inline-flex items-center gap-1.5 px-4 py-1.5 text-xs font-bold uppercase tracking-widest text-brandBlue dark:text-blue-400 bg-brandBlue/10 rounded-full border border-brandBlue/20">
            <CheckCircle2 className="w-3.5 h-3.5" /> Next-Generation Examination Integrity
          </span>
          <h1 className="text-5xl sm:text-7xl font-extrabold tracking-tight leading-[1.1] max-w-5xl mx-auto">
            AI Powered <span className="bg-gradient-to-r from-brandBlue via-violet-400 to-brandPurple bg-clip-text text-transparent">Smart Exam Proctoring</span> System
          </h1>
          <p className="max-w-3xl mx-auto text-lg sm:text-xl text-slate-500 dark:text-slate-400 font-light leading-relaxed">
            Secure Online Examinations with Artificial Intelligence and Computer Vision. Experience automated tracking of gaze shifts, device usage, and tab switching.
          </p>
        </motion.div>

        {/* Buttons */}
        <div className="mt-10 flex flex-col sm:flex-row justify-center items-center gap-4">
          <button 
            onClick={handleStartExam}
            className="w-full sm:w-auto px-8 py-4 font-bold text-white bg-gradient-to-r from-brandBlue to-brandPurple rounded-xl shadow-2xl shadow-brandBlue/25 hover:shadow-brandBlue/45 hover:scale-[1.02] active:scale-[0.98] transition-all flex items-center justify-center space-x-2"
          >
            <span>Start Exam</span>
            <ArrowRight className="w-4 h-4" />
          </button>
          
          <button 
            onClick={handleAdminLogin}
            className="w-full sm:w-auto px-8 py-4 font-bold border border-gray-300 dark:border-darkBorder rounded-xl hover:bg-slate-200 dark:hover:bg-darkCard transition-all"
          >
            Admin Login
          </button>
          
          <a 
            href="#features"
            className="px-6 py-4 font-bold text-brandBlue dark:text-blue-400 hover:underline flex items-center space-x-1"
          >
            <span>Learn More</span>
            <ChevronRight className="w-4 h-4" />
          </a>
        </div>
      </section>

      {/* Statistics Section (Counters) */}
      <section className="relative z-10 max-w-7xl mx-auto px-6 py-12">
        <div className="grid grid-cols-2 md:grid-cols-4 gap-6 p-8 rounded-3xl border border-gray-200 dark:border-darkBorder/40 bg-white/40 dark:bg-darkCard/40 backdrop-blur-xl shadow-2xl">
          <div className="text-center space-y-1">
            <p className="text-3xl sm:text-5xl font-extrabold text-brandBlue">{studentsCount.toLocaleString()}+</p>
            <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">Students Proctored</p>
          </div>
          <div className="text-center space-y-1">
            <p className="text-3xl sm:text-5xl font-extrabold text-brandPurple">{institutionsCount}+</p>
            <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">Institutions Trusting Us</p>
          </div>
          <div className="text-center space-y-1">
            <p className="text-3xl sm:text-5xl font-extrabold text-emerald-400">{accuracyCount}%</p>
            <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">Detection Accuracy</p>
          </div>
          <div className="text-center space-y-1">
            <p className="text-3xl sm:text-5xl font-extrabold text-amber-500">24x7</p>
            <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">Continuous Monitoring</p>
          </div>
        </div>
      </section>

      {/* Interactive Feature Cards */}
      <section id="features" className="relative z-10 max-w-7xl mx-auto px-6 py-24 border-t border-gray-200 dark:border-darkBorder/30">
        <div className="text-center space-y-4">
          <h2 className="text-3xl sm:text-5xl font-extrabold tracking-tight">Security Features Designed for Complete Integrity</h2>
          <p className="max-w-2xl mx-auto text-slate-500 dark:text-slate-400 text-sm sm:text-base leading-relaxed">
            Multi-tiered detection checks running directly in the browser to identify and register anomalies instantly.
          </p>
        </div>

        <div className="mt-16 grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-8">
          {features.map((feat, idx) => (
            <motion.div 
              key={idx}
              whileHover={{ y: -5 }}
              className="p-8 rounded-2xl border border-gray-200 dark:border-darkBorder/40 bg-white/60 dark:bg-darkCard/50 backdrop-blur-md hover:shadow-2xl hover:shadow-brandBlue/5 transition-all relative group overflow-hidden"
            >
              <div className="absolute top-0 right-0 w-24 h-24 bg-brandBlue/5 rounded-bl-full group-hover:scale-125 transition-transform duration-300"></div>
              <div className="p-3 bg-slate-100 dark:bg-slate-800/80 rounded-xl w-fit relative z-10">
                {feat.icon}
              </div>
              <h3 className="mt-6 text-xl font-bold relative z-10">{feat.title}</h3>
              <p className="mt-3 text-sm text-slate-500 dark:text-slate-400 leading-relaxed relative z-10">{feat.desc}</p>
            </motion.div>
          ))}
        </div>
      </section>

      {/* Workflow Section (Timeline) */}
      <section className="relative z-10 max-w-7xl mx-auto px-6 py-24 border-t border-gray-200 dark:border-darkBorder/30 bg-slate-900/10 dark:bg-slate-900/30 rounded-3xl my-10">
        <div className="text-center space-y-4">
          <span className="px-3 py-1 text-xs font-bold uppercase tracking-widest text-brandPurple bg-brandPurple/10 rounded-full border border-brandPurple/20">Operations Pipeline</span>
          <h2 className="text-3xl sm:text-5xl font-extrabold">Seamless Exam Compliance Pipeline</h2>
          <p className="max-w-2xl mx-auto text-slate-500 dark:text-slate-400 text-sm">Follow our transparent timeline of identity and neural network scans.</p>
        </div>

        {/* Timeline representation */}
        <div className="mt-16 relative">
          <div className="absolute left-4 sm:left-1/2 top-0 bottom-0 w-0.5 bg-gradient-to-b from-brandBlue via-brandPurple to-emerald-500 transform sm:-translate-x-1/2"></div>
          
          <div className="space-y-12">
            {workflowSteps.map((step, idx) => {
              const isEven = idx % 2 === 0;
              return (
                <div key={idx} className="relative flex flex-col sm:flex-row items-start sm:items-center">
                  <div className={`flex w-full sm:w-1/2 justify-start ${isEven ? 'sm:justify-end sm:pr-12' : 'sm:order-2 sm:pl-12'}`}>
                    <div className="ml-10 sm:ml-0 max-w-sm p-6 rounded-2xl border border-gray-200 dark:border-darkBorder/40 bg-white/50 dark:bg-darkCard/60 backdrop-blur-md hover:border-brandPurple/30 transition-all shadow-xl">
                      <span className="text-[10px] uppercase font-extrabold tracking-widest text-brandPurple">Step {idx + 1}</span>
                      <h4 className="text-base font-bold mt-1">{step.label}</h4>
                      <p className="text-xs text-slate-500 dark:text-slate-400 mt-2 leading-relaxed">{step.desc}</p>
                    </div>
                  </div>

                  <div className="absolute left-2.5 sm:left-1/2 w-3.5 h-3.5 rounded-full border-4 border-darkBg bg-brandBlue shadow-lg transform -translate-x-1/2 z-10"></div>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* Tech Section */}
      <section className="relative z-10 max-w-7xl mx-auto px-6 py-20 border-t border-gray-200 dark:border-darkBorder/30">
        <div className="text-center space-y-4">
          <h3 className="text-2xl sm:text-4xl font-extrabold">Fully Integrated AI Stack</h3>
          <p className="text-slate-500 text-sm">Supported by industry-standard neural libraries and modern platforms.</p>
        </div>
        <div className="mt-12 grid grid-cols-2 sm:grid-cols-4 gap-4">
          {techStack.map((tech, idx) => (
            <div key={idx} className="p-5 border border-gray-200 dark:border-darkBorder/40 rounded-2xl bg-white/40 dark:bg-darkCard/30 backdrop-blur-md flex flex-col items-center justify-center text-center">
              <span className={`text-xl font-bold tracking-tight ${tech.color}`}>{tech.name}</span>
              <span className="text-[10px] font-semibold text-slate-500 mt-1 uppercase tracking-wider">{tech.desc}</span>
            </div>
          ))}
        </div>
      </section>

      {/* Testimonials */}
      <section className="relative z-10 max-w-7xl mx-auto px-6 py-24 border-t border-gray-200 dark:border-darkBorder/30 bg-slate-900/5 dark:bg-slate-900/20 rounded-3xl">
        <div className="text-center space-y-4">
          <span className="px-3 py-1 text-xs font-bold uppercase tracking-widest text-brandBlue bg-brandBlue/10 rounded-full border border-brandBlue/20">Success Stories</span>
          <h2 className="text-3xl sm:text-5xl font-extrabold">Trusted by Top Educators</h2>
          <p className="text-slate-500 text-sm">Hear from universities and institutions enforcing clean testing guidelines.</p>
        </div>

        <div className="mt-16 grid grid-cols-1 md:grid-cols-3 gap-8">
          {testimonials.map((test, idx) => (
            <div key={idx} className="p-8 rounded-2xl border border-gray-200 dark:border-darkBorder/40 bg-white/60 dark:bg-darkCard/50 backdrop-blur-md flex flex-col justify-between shadow-lg">
              <div className="space-y-4">
                <div className="flex space-x-1 text-amber-400">
                  {[...Array(test.rating)].map((_, i) => <Star key={i} className="w-4 h-4 fill-current" />)}
                </div>
                <p className="text-sm text-slate-500 dark:text-slate-300 italic leading-relaxed">"{test.text}"</p>
              </div>
              <div className="mt-6 pt-5 border-t border-darkBorder/30 flex items-center space-x-3">
                <div className="w-10 h-10 rounded-full bg-gradient-to-br from-brandBlue to-brandPurple flex items-center justify-center text-white font-extrabold text-sm uppercase">
                  {test.name.charAt(0)}{test.name.split(' ').pop()?.charAt(0)}
                </div>
                <div>
                  <h4 className="text-sm font-bold">{test.name}</h4>
                  <p className="text-xs text-slate-500">{test.role}</p>
                </div>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* Accordion FAQ Section */}
      <section className="relative z-10 max-w-4xl mx-auto px-6 py-24 border-t border-gray-200 dark:border-darkBorder/30">
        <h2 className="text-3xl sm:text-4xl font-extrabold text-center mb-12">Frequently Asked Questions</h2>
        
        <div className="space-y-4">
          {faqs.map((faq, idx) => {
            const isOpen = activeFaq === idx;
            return (
              <div 
                key={idx} 
                className="border border-gray-200 dark:border-darkBorder/40 rounded-2xl bg-white/40 dark:bg-darkCard/30 backdrop-blur-md overflow-hidden"
              >
                <button
                  onClick={() => setActiveFaq(isOpen ? null : idx)}
                  className="w-full text-left p-6 flex justify-between items-center hover:bg-slate-100 dark:hover:bg-slate-900/35 transition-colors"
                >
                  <span className="font-bold text-sm sm:text-base">{faq.q}</span>
                  <HelpCircle className={`w-5 h-5 text-brandBlue transition-transform ${isOpen ? 'rotate-180' : ''}`} />
                </button>
                <AnimatePresence>
                  {isOpen && (
                    <motion.div
                      initial={{ height: 0 }}
                      animate={{ height: 'auto' }}
                      exit={{ height: 0 }}
                      className="overflow-hidden"
                    >
                      <div className="px-6 pb-6 text-xs sm:text-sm text-slate-500 dark:text-slate-400 border-t border-darkBorder/20 pt-4 leading-relaxed">
                        {faq.a}
                      </div>
                    </motion.div>
                  )}
                </AnimatePresence>
              </div>
            );
          })}
        </div>
      </section>

      {/* Footer */}
      <footer className="relative z-10 border-t border-gray-200 dark:border-darkBorder/40 bg-white/20 dark:bg-darkCard/10 backdrop-blur-md py-12 text-slate-500 text-xs text-center">
        <div className="max-w-7xl mx-auto px-6 flex flex-col sm:flex-row items-center justify-between gap-6">
          <div className="flex items-center space-x-2">
            <Zap className="w-5 h-5 text-brandBlue" />
            <span className="font-extrabold text-base tracking-tight bg-gradient-to-r from-brandBlue to-brandPurple bg-clip-text text-transparent">
              AegisProctor
            </span>
          </div>
          <p>© {new Date().getFullYear()} AegisProctor Smart Examination Proctoring. Made with ❤️ for educational integrity.</p>
          <div className="flex space-x-4 text-xs font-semibold text-slate-400">
            <a href="#" className="hover:text-white">Privacy Policy</a>
            <a href="#" className="hover:text-white">Terms of Use</a>
            <a href="#" className="hover:text-white">Documentation</a>
          </div>
        </div>
      </footer>

    </div>
  );
}
