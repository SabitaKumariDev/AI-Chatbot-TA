import React, { useState, useEffect, useRef } from 'react';
import './App.css';
import { Button } from './components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from './components/ui/card';
import { Input } from './components/ui/input';
import { Label } from './components/ui/label';
import { Tabs, TabsContent, TabsList, TabsTrigger } from './components/ui/tabs';
import { Textarea } from './components/ui/textarea';
import { toast, Toaster } from 'sonner';
import { Upload, Send, BookOpen, Database, BarChart3, Trash2, Plus, MessageSquare, BookOpenCheck, Link, CheckCircle, XCircle, Loader, Clock } from 'lucide-react';

const API_URL = process.env.REACT_APP_BACKEND_URL + '/api';

function App() {
  const [user, setUser] = useState(null);
  const [token, setToken] = useState(null);
  const [messages, setMessages] = useState([]);
  const [question, setQuestion] = useState('');
  const [loading, setLoading] = useState(false);
  const [isStreaming, setIsStreaming] = useState(false);
  const [documents, setDocuments] = useState([]);
  const [stats, setStats] = useState(null);
  // Conversations
  const [conversations, setConversations] = useState([]);
  const [currentConvId, setCurrentConvId] = useState(null);
  // Courses / Workspaces
  const [courses, setCourses] = useState([]);
  const [selectedCourseId, setSelectedCourseId] = useState('');
  // Enrollment management
  const [enrollments, setEnrollments] = useState({});  // course_id -> students array
  const [allStudents, setAllStudents] = useState([]);
  const [selectedCourseForEnrollment, setSelectedCourseForEnrollment] = useState(null);
  const [enrollmentEmail, setEnrollmentEmail] = useState('');
  // Professor registration toggle
  const [isProfessorReg, setIsProfessorReg] = useState(false);
  // Course creation form
  const [newCourseForm, setNewCourseForm] = useState({ name: '', code: '', description: '' });
  // Async ingestion jobs
  const [uploadJobs, setUploadJobs] = useState([]);
  const [webUrl, setWebUrl] = useState('');
  const pollIntervalsRef = useRef({});  // job_id → intervalId

  const messagesEndRef = useRef(null);
  // tokenRef keeps the latest token accessible inside long-lived setInterval callbacks
  // without stale closure issues (avoids "Bearer null" on polling requests).
  const tokenRef = useRef(null);
  useEffect(() => { tokenRef.current = token; }, [token]);

  // Restore session from localStorage on mount
  useEffect(() => {
    const savedToken = localStorage.getItem('classrag_token');
    const savedUser = localStorage.getItem('classrag_user');
    if (savedToken && savedUser) {
      try {
        setToken(savedToken);
        setUser(JSON.parse(savedUser));
      } catch {
        localStorage.removeItem('classrag_token');
        localStorage.removeItem('classrag_user');
      }
    }
  }, []);

  // Load conversations + courses when user logs in (or session is restored)
  useEffect(() => {
    if (user && token) {
      loadConversations();
      loadCourses();
    }
  }, [user]); // eslint-disable-line

  // Auto-scroll chat to bottom when new content arrives
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  // Authenticated fetch helper — adds Bearer header, handles 401 expiry
  const authFetch = async (url, options = {}) => {
    const response = await fetch(url, {
      ...options,
      headers: { ...options.headers, Authorization: `Bearer ${token}` },
    });
    if (response.status === 401) {
      setUser(null);
      setToken(null);
      localStorage.removeItem('classrag_token');
      localStorage.removeItem('classrag_user');
      toast.error('Session expired. Please log in again.');
      throw new Error('Session expired');
    }
    return response;
  };

  // Auth functions
  const handleRegister = async (e) => {
    e.preventDefault();
    const formData = new FormData(e.target);
    const data = {
      email: formData.get('email'),
      password: formData.get('password'),
      full_name: formData.get('fullName'),
      professor_code: isProfessorReg ? formData.get('professorCode') : undefined,
    };

    setLoading(true);
    try {
      const response = await fetch(`${API_URL}/auth/register`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data),
      });
      const result = await response.json();
      if (response.ok) {
        setUser(result.user);
        setToken(result.access_token);
        localStorage.setItem('classrag_token', result.access_token);
        localStorage.setItem('classrag_user', JSON.stringify(result.user));
        toast.success(`Welcome ${result.user.full_name}! Registered as ${result.user.role}.`);
      } else {
        toast.error(result.detail || 'Registration failed');
      }
    } catch (error) {
      toast.error('Connection error: ' + error.message);
    } finally {
      setLoading(false);
    }
  };

  const handleLogin = async (e) => {
    e.preventDefault();
    const formData = new FormData(e.target);
    const data = { email: formData.get('email'), password: formData.get('password') };
    setLoading(true);
    try {
      const response = await fetch(`${API_URL}/auth/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data),
      });
      const result = await response.json();
      if (response.ok) {
        setUser(result.user);
        setToken(result.access_token);
        localStorage.setItem('classrag_token', result.access_token);
        localStorage.setItem('classrag_user', JSON.stringify(result.user));
        toast.success(`Welcome back ${result.user.full_name}!`);
      } else {
        toast.error(result.detail || 'Login failed');
      }
    } catch (error) {
      toast.error('Connection error: ' + error.message);
    } finally {
      setLoading(false);
    }
  };

  // ─── Async ingestion helpers ──────────────────────────────────────────────

  // Start polling a job every 2s until terminal state.
  // Uses tokenRef.current (not authFetch) to avoid stale closure over token state.
  // Handles 429: backs off to slower interval for 30s before resuming.
  const startPolling = (job_id, intervalMs = 2000) => {
    if (pollIntervalsRef.current[job_id]) return; // already polling
    const interval = setInterval(async () => {
      const currentToken = tokenRef.current;
      if (!currentToken) {
        clearInterval(interval);
        delete pollIntervalsRef.current[job_id];
        return;
      }
      try {
        const resp = await fetch(`${API_URL}/jobs/${job_id}`, {
          headers: { Authorization: `Bearer ${currentToken}` },
        });
        if (resp.status === 401) {
          clearInterval(interval);
          delete pollIntervalsRef.current[job_id];
          return;
        }
        // 429: back off — stop current interval, restart at 10s after 30s pause
        if (resp.status === 429) {
          clearInterval(interval);
          delete pollIntervalsRef.current[job_id];
          setTimeout(() => startPolling(job_id, 10000), 30000);
          return;
        }
        const job = await resp.json();
        setUploadJobs(prev => prev.map(j => j.job_id === job_id ? { ...j, ...job } : j));
        if (['completed', 'failed'].includes(job.status)) {
          clearInterval(interval);
          delete pollIntervalsRef.current[job_id];
          if (job.status === 'completed') {
            toast.success(`Ingestion complete: ${job.filename || job.url} (${job.chunks_created} chunks)`);
          } else {
            toast.error(`Ingestion failed: ${job.error || 'Unknown error'}`);
          }
        }
      } catch {
        clearInterval(interval);
        delete pollIntervalsRef.current[job_id];
      }
    }, intervalMs);
    pollIntervalsRef.current[job_id] = interval;
  };

  // Load recent jobs for the upload tab
  const loadJobs = async () => {
    try {
      const resp = await authFetch(`${API_URL}/jobs?limit=10`);
      const data = await resp.json();
      const jobs = (data.jobs || []).map(j => ({
        job_id: j.id,
        filename: j.filename,
        url: j.url,
        input_type: j.input_type,
        status: j.status,
        progress: j.progress,
        current_step: j.current_step,
        error: j.error,
        chunks_created: j.chunks_created,
        created_at: j.created_at,
      }));
      setUploadJobs(jobs);
      // Resume polling for any in-progress jobs
      jobs.forEach(j => {
        if (['queued', 'processing', 'retrying'].includes(j.status)) {
          startPolling(j.job_id);
        }
      });
    } catch (err) {
      if (err.message !== 'Session expired') console.error('Error loading jobs:', err);
    }
  };

  // Upload document (now async — enqueues Celery job)
  const handleUpload = async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    e.target.value = ''; // reset input

    // Client-side file type validation (matches backend allowed types)
    const ext = file.name.split('.').pop().toLowerCase();
    const supported = ['pdf', 'docx', 'pptx', 'txt'];
    if (!supported.includes(ext)) {
      toast.error(`Unsupported file type: ${ext}`);
      return;
    }

    const formData = new FormData();
    formData.append('file', file);
    if (selectedCourseId) formData.append('course_id', selectedCourseId);

    setLoading(true);
    try {
      const response = await authFetch(`${API_URL}/ingest/upload`, { method: 'POST', body: formData });
      // Read body ONCE upfront to avoid "body already used" / "clone" errors from proxy middleware
      let bodyText = null;
      try { bodyText = await response.text(); } catch { /* body unreadable */ }

      // 429: upload rate limit exceeded
      if (response.status === 429 && bodyText) {
        let retryAfter = 3600;
        try { retryAfter = JSON.parse(bodyText).detail?.retry_after || 3600; } catch { /* ignore */ }
        const mins = Math.ceil(retryAfter / 60);
        toast.error(`Upload limit reached. Please try again in ${mins} minute${mins === 1 ? '' : 's'}.`);
        setLoading(false);
        return;
      }

      if (response.ok && bodyText) {
        const result = JSON.parse(bodyText);
        const jobEntry = {
          job_id: result.job_id,
          filename: result.filename,
          input_type: 'file',
          status: 'queued',
          progress: 0,
          current_step: 'queued',
        };
        setUploadJobs(prev => [jobEntry, ...prev]);
        startPolling(result.job_id);
        toast.success(`"${result.filename}" queued for processing`);
      } else {
        let errorDetail = 'Upload failed';
        if (bodyText) {
          try { errorDetail = JSON.parse(bodyText).detail || errorDetail; } catch { /* ignore */ }
        }
        toast.error(errorDetail);
      }
    } catch (error) {
      if (error.message !== 'Session expired') toast.error('Error: ' + error.message);
    }
    setLoading(false);
  };

  // Ingest a URL (async — enqueues Celery job)
  const handleWebIngest = async (e) => {
    e.preventDefault();
    if (!webUrl.trim()) return;
    const url = webUrl.trim();
    setWebUrl('');

    const formData = new URLSearchParams();
    formData.append('url', url);
    if (selectedCourseId) formData.append('course_id', selectedCourseId);

    try {
      const response = await authFetch(`${API_URL}/ingest/web`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: formData.toString(),
      });

      // 429: ingest rate limit exceeded
      if (response.status === 429) {
        let retryAfter = 3600;
        try { const d = await response.json(); retryAfter = d.detail?.retry_after || 3600; } catch { /* ignore */ }
        const mins = Math.ceil(retryAfter / 60);
        toast.error(`URL ingestion limit reached. Please try again in ${mins} minute${mins === 1 ? '' : 's'}.`);
        return;
      }

      const result = await response.json();
      if (response.ok) {
        const jobEntry = {
          job_id: result.job_id,
          url: result.url,
          input_type: 'url',
          status: 'queued',
          progress: 0,
          current_step: 'queued',
        };
        setUploadJobs(prev => [jobEntry, ...prev]);
        startPolling(result.job_id);
        toast.success('URL queued for ingestion');
      } else {
        toast.error(result.detail || 'URL ingestion failed');
      }
    } catch (error) {
      if (error.message !== 'Session expired') toast.error('Error: ' + error.message);
    }
  };

  // Ask question — uses SSE streaming endpoint
  const handleAsk = async (e) => {
    e.preventDefault();
    if (!question.trim() || isStreaming) return;

    const currentQuestion = question.trim();
    setQuestion('');
    setLoading(true);
    setIsStreaming(true);

    // Append user message + empty assistant placeholder
    setMessages(prev => [
      ...prev,
      { role: 'user', content: currentQuestion },
      { role: 'assistant', content: '', streaming: true, citations: [] }
    ]);

    try {
      const formData = new URLSearchParams();
      formData.append('question', currentQuestion);
      if (selectedCourseId) formData.append('course_id', selectedCourseId);
      if (currentConvId) formData.append('conversation_id', currentConvId);

      const response = await authFetch(`${API_URL}/ask/stream`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: formData.toString(),
      });

      // 429: rate limit before stream starts — show inline error
      if (response.status === 429) {
        let retryAfter = 60;
        try {
          // Guard against proxy/recorder pre-consuming the response body
          if (!response.bodyUsed) {
            const d = await response.json();
            retryAfter = d.detail?.retry_after || 60;
          }
        } catch { /* ignore — use default retryAfter */ }
        const errMsg = `Too many questions. Please wait ${retryAfter} second${retryAfter === 1 ? '' : 's'} before asking again.`;
        toast.error(errMsg);
        setMessages(prev => {
          const msgs = [...prev];
          if (msgs[msgs.length - 1]?.streaming) {
            msgs[msgs.length - 1] = { role: 'assistant', content: errMsg, streaming: false, citations: [], isRateLimit: true };
          }
          return msgs;
        });
        setLoading(false);
        setIsStreaming(false);
        return;
      }

      if (!response.ok) {
        throw new Error(`Server error ${response.status}`);
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';

      const updateLastMsg = (updater) =>
        setMessages(prev => {
          const msgs = [...prev];
          msgs[msgs.length - 1] = updater(msgs[msgs.length - 1]);
          return msgs;
        });

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const parts = buffer.split('\n\n');
        buffer = parts.pop() ?? '';

        for (const part of parts) {
          if (!part.startsWith('data: ')) continue;
          const raw = part.slice(6).trim();
          if (!raw) continue;

          let event;
          try { event = JSON.parse(raw); } catch { continue; }

          if (event.delta !== undefined) {
            updateLastMsg(msg => ({ ...msg, content: msg.content + event.delta }));
          }

          if (event.done) {
            updateLastMsg(msg => ({
              ...msg,
              streaming: false,
              citations: event.citations ?? [],
            }));
            if (event.conversation_id) {
              setCurrentConvId(event.conversation_id);
              setTimeout(() => loadConversations(), 600);
            }
          }
        }
      }
    } catch (error) {
      toast.error('Error: ' + error.message);
      setMessages(prev => {
        const msgs = [...prev];
        if (msgs[msgs.length - 1]?.streaming) {
          msgs[msgs.length - 1] = {
            role: 'assistant',
            content: msgs[msgs.length - 1].content || 'An error occurred. Please try again.',
            streaming: false,
            citations: [],
          };
        }
        return msgs;
      });
    } finally {
      setLoading(false);
      setIsStreaming(false);
    }
  };

  const formatCitation = (citation) => {
    if (citation.source_type === 'pdf') {
      return `PDF: ${citation.filename}${citation.page_number ? `, p.${citation.page_number}` : ''}`;
    } else if (citation.source_type === 'web') {
      return `Web: ${citation.url}`;
    } else {
      return `${citation.source_type}: ${citation.filename || citation.url}`;
    }
  };

  // Load documents
  const loadDocuments = async () => {
    try {
      const response = await authFetch(`${API_URL}/admin/documents`);
      const result = await response.json();
      setDocuments(result.documents || []);
    } catch (error) {
      if (error.message !== 'Session expired') toast.error('Error loading documents');
    }
  };

  // Load stats
  const loadStats = async () => {
    try {
      const response = await authFetch(`${API_URL}/admin/stats`);
      const result = await response.json();
      setStats(result);
    } catch (error) {
      if (error.message !== 'Session expired') toast.error('Error loading stats');
    }
  };

  // Delete document
  const handleDeleteDocument = async (documentId, filename) => {
    if (!window.confirm(`Are you sure you want to delete "${filename}"?`)) return;

    try {
      const response = await authFetch(`${API_URL}/admin/documents/${documentId}`, {
        method: 'DELETE',
      });
      const result = await response.json();
      if (response.ok) {
        toast.success(result.message);
        loadDocuments();
      } else {
        toast.error(result.detail || 'Delete failed');
      }
    } catch (error) {
      if (error.message !== 'Session expired') toast.error('Error: ' + error.message);
    }
  };

  // Reset database
  const handleReset = async () => {
    if (!window.confirm('Are you sure you want to reset the entire knowledge base?')) return;

    try {
      const response = await authFetch(`${API_URL}/admin/reset`, { method: 'POST' });
      const result = await response.json();
      if (response.ok) {
        toast.success('Knowledge base reset successfully');
        setMessages([]);
        setDocuments([]);
      } else {
        toast.error(result.detail || 'Reset failed');
      }
    } catch (error) {
      if (error.message !== 'Session expired') toast.error('Error: ' + error.message);
    }
  };

  // ─── Sprint 3: Missing functions ───────────────────────────────────────────

  const loadConversations = async () => {
    try {
      const response = await authFetch(`${API_URL}/conversations`);
      const result = await response.json();
      setConversations(result.conversations || []);
    } catch (error) {
      if (error.message !== 'Session expired') console.error('Error loading conversations:', error);
    }
  };

  const loadCourses = async () => {
    try {
      const response = await authFetch(`${API_URL}/courses`);
      const result = await response.json();
      setCourses(result.courses || []);
    } catch (error) {
      if (error.message !== 'Session expired') console.error('Error loading courses:', error);
    }
  };

  const handleCreateCourse = async (e) => {
    e.preventDefault();
    const { name, code, description } = newCourseForm;
    if (!name.trim() || !code.trim()) {
      toast.error('Course name and code are required');
      return;
    }
    const formData = new URLSearchParams();
    formData.append('name', name.trim());
    formData.append('code', code.trim());
    formData.append('description', description.trim());
    try {
      const response = await authFetch(`${API_URL}/courses`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: formData.toString(),
      });
      const result = await response.json();
      if (response.ok) {
        toast.success(`Course "${result.name}" (${result.code}) created!`);
        setNewCourseForm({ name: '', code: '', description: '' });
        loadCourses();
      } else {
        toast.error(result.detail || 'Failed to create course');
      }
    } catch (error) {
      if (error.message !== 'Session expired') toast.error('Error: ' + error.message);
    }
  };

  const selectConversation = async (conv) => {
    setCurrentConvId(conv.id);
    if (conv.course_id) setSelectedCourseId(conv.course_id);
    try {
      const response = await authFetch(`${API_URL}/conversations/${conv.id}/messages`);
      const result = await response.json();
      const loaded = (result.messages || []).map(m => ({
        role: m.role,
        content: m.content,
        citations: m.citations || [],
        streaming: false,
      }));
      setMessages(loaded);
    } catch (error) {
      if (error.message !== 'Session expired') toast.error('Error loading conversation');
    }
  };

  const startNewConversation = () => {
    setCurrentConvId(null);
    setMessages([]);
  };

  // ─── Enrollment management functions ───────────────────────────────────────

  const loadAllStudents = async () => {
    try {
      const response = await authFetch(`${API_URL}/students`);
      const result = await response.json();
      setAllStudents(result.students || []);
    } catch (error) {
      if (error.message !== 'Session expired') console.error('Error loading students:', error);
    }
  };

  const loadCourseStudents = async (courseId) => {
    try {
      const response = await authFetch(`${API_URL}/courses/${courseId}/students`);
      const result = await response.json();
      setEnrollments(prev => ({ ...prev, [courseId]: result.students || [] }));
      return result.students || [];
    } catch (error) {
      if (error.message !== 'Session expired') {
        toast.error('Error loading enrolled students');
      }
      return [];
    }
  };

  const handleEnrollStudent = async (courseId) => {
    if (!enrollmentEmail.trim()) {
      toast.error('Please enter a student email');
      return;
    }
    const formData = new URLSearchParams();
    formData.append('student_email', enrollmentEmail.trim());
    try {
      const response = await authFetch(`${API_URL}/courses/${courseId}/enroll`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: formData.toString(),
      });
      const result = await response.json();
      if (response.ok) {
        toast.success(result.message);
        setEnrollmentEmail('');
        await loadCourseStudents(courseId);
      } else {
        toast.error(result.detail || 'Enrollment failed');
      }
    } catch (error) {
      if (error.message !== 'Session expired') toast.error('Error: ' + error.message);
    }
  };

  const handleUnenrollStudent = async (courseId, studentEmail) => {
    if (!window.confirm(`Remove ${studentEmail} from this course?`)) return;
    try {
      const response = await authFetch(`${API_URL}/courses/${courseId}/enroll/${studentEmail}`, {
        method: 'DELETE',
      });
      const result = await response.json();
      if (response.ok) {
        toast.success(result.message);
        await loadCourseStudents(courseId);
      } else {
        toast.error(result.detail || 'Unenrollment failed');
      }
    } catch (error) {
      if (error.message !== 'Session expired') toast.error('Error: ' + error.message);
    }
  };

  const toggleEnrollmentPanel = async (course) => {
    if (selectedCourseForEnrollment?.id === course.id) {
      setSelectedCourseForEnrollment(null);
    } else {
      setSelectedCourseForEnrollment(course);
      await loadCourseStudents(course.id);
      if (allStudents.length === 0) await loadAllStudents();
    }
  };

  if (!user) {
    return (
      <div className="min-h-screen bg-gradient-to-br from-blue-50 via-white to-purple-50 flex items-center justify-center p-4">
        <Toaster position="top-right" />
        <Card className="w-full max-w-md">
          <CardHeader>
            <CardTitle className="text-3xl font-bold text-center bg-gradient-to-r from-blue-600 to-purple-600 bg-clip-text text-transparent">
              🎓 ClassroomRAG
            </CardTitle>
            <CardDescription className="text-center">
              Free AI Chatbot for Professors & Students
            </CardDescription>
          </CardHeader>
          <CardContent>
            <Tabs defaultValue="login">
              <TabsList className="grid w-full grid-cols-2">
                <TabsTrigger value="login">Login</TabsTrigger>
                <TabsTrigger value="register">Register</TabsTrigger>
              </TabsList>
              
              <TabsContent value="login">
                <form onSubmit={handleLogin} className="space-y-4">
                  <div>
                    <Label htmlFor="login-email">Email</Label>
                    <Input id="login-email" name="email" type="email" placeholder="your@email.com" required />
                  </div>
                  <div>
                    <Label htmlFor="login-password">Password</Label>
                    <Input id="login-password" name="password" type="password" required />
                  </div>
                  <Button type="submit" className="w-full" disabled={loading} data-testid="login-button">
                    {loading ? 'Logging in...' : 'Login'}
                  </Button>
                </form>
              </TabsContent>
              
              <TabsContent value="register">
                <form onSubmit={handleRegister} className="space-y-4">
                  <div>
                    <Label htmlFor="reg-email">Email</Label>
                    <Input id="reg-email" name="email" type="email" placeholder="your@email.com" required />
                  </div>
                  <div>
                    <Label htmlFor="reg-password">Password</Label>
                    <Input id="reg-password" name="password" type="password" required />
                  </div>
                  <div>
                    <Label htmlFor="reg-name">Full Name</Label>
                    <Input id="reg-name" name="fullName" placeholder="John Doe" required />
                  </div>
                  <div className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      id="prof-toggle"
                      checked={isProfessorReg}
                      onChange={e => setIsProfessorReg(e.target.checked)}
                      className="h-4 w-4 cursor-pointer"
                      data-testid="professor-toggle"
                    />
                    <Label htmlFor="prof-toggle" className="cursor-pointer">Registering as Professor?</Label>
                  </div>
                  {isProfessorReg && (
                    <div>
                      <Label htmlFor="reg-prof-code">Professor Code</Label>
                      <Input
                        id="reg-prof-code"
                        name="professorCode"
                        type="password"
                        placeholder="Enter professor registration code"
                        required={isProfessorReg}
                        data-testid="professor-code-input"
                      />
                    </div>
                  )}
                  <Button type="submit" className="w-full" disabled={loading} data-testid="register-button">
                    {loading ? 'Registering...' : 'Register'}
                  </Button>
                </form>
              </TabsContent>
            </Tabs>
          </CardContent>
        </Card>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-blue-50 via-white to-purple-50">
      <Toaster position="top-right" />
      
      {/* Header */}
      <div className="bg-white shadow-sm border-b">
        <div className="max-w-7xl mx-auto px-4 py-4 flex justify-between items-center">
          <div>
            <h1 className="text-2xl font-bold bg-gradient-to-r from-blue-600 to-purple-600 bg-clip-text text-transparent">
              🎓 ClassroomRAG
            </h1>
            <div className="flex items-center gap-2">
              <p className="text-sm text-gray-600">Welcome, {user.full_name}</p>
              <span className={`px-2 py-0.5 text-xs rounded-full ${
                user.role === 'professor' 
                  ? 'bg-purple-100 text-purple-800 font-semibold' 
                  : 'bg-blue-100 text-blue-800'
              }`}>
                {user.role === 'professor' ? '👨‍🏫 Professor' : '👨‍🎓 Student'}
              </span>
            </div>
          </div>
          <Button
            onClick={() => {
              setUser(null);
              setToken(null);
              localStorage.removeItem('classrag_token');
              localStorage.removeItem('classrag_user');
            }}
            variant="outline"
          >Logout</Button>
        </div>
      </div>

      <div className="max-w-7xl mx-auto p-4">
        <Tabs defaultValue="chat" className="space-y-4">
          <TabsList className={`grid w-full ${user.role === 'professor' ? 'grid-cols-4' : 'grid-cols-3'}`}>
            <TabsTrigger value="chat"><Send className="w-4 h-4 mr-2" />Chat</TabsTrigger>
            <TabsTrigger value="upload" onClick={loadJobs}><Upload className="w-4 h-4 mr-2" />Upload</TabsTrigger>
            <TabsTrigger value="docs" onClick={loadDocuments}><BookOpen className="w-4 h-4 mr-2" />Documents</TabsTrigger>
            {user.role === 'professor' && (
              <TabsTrigger value="admin" onClick={() => { loadStats(); loadCourses(); }}><BarChart3 className="w-4 h-4 mr-2" />Admin</TabsTrigger>
            )}
          </TabsList>

          {/* Chat Tab */}
          <TabsContent value="chat" data-testid="chat-tab">
            <div className="flex gap-4">
              {/* Conversation Sidebar */}
              <div className="w-56 flex-shrink-0 space-y-2">
                <Button
                  onClick={startNewConversation}
                  className="w-full"
                  variant="outline"
                  size="sm"
                  data-testid="new-chat-btn"
                >
                  <Plus className="w-4 h-4 mr-1" /> New Chat
                </Button>
                {courses.length > 0 && (
                  <select
                    className="w-full text-sm p-2 border rounded bg-white"
                    value={selectedCourseId}
                    onChange={e => setSelectedCourseId(e.target.value)}
                    data-testid="sidebar-course-select"
                  >
                    <option value="">All Courses</option>
                    {courses.map(c => (
                      <option key={c.id} value={c.id}>{c.code}: {c.name}</option>
                    ))}
                  </select>
                )}
                <Card className="overflow-hidden">
                  <CardHeader className="py-2 px-3">
                    <p className="text-xs font-semibold text-gray-500 uppercase tracking-wide">History</p>
                  </CardHeader>
                  <CardContent className="p-2 max-h-80 overflow-y-auto">
                    {conversations.length === 0 ? (
                      <p className="text-xs text-gray-400 text-center py-3">No conversations yet</p>
                    ) : (
                      <div className="space-y-1">
                        {conversations.map(conv => (
                          <button
                            key={conv.id}
                            onClick={() => selectConversation(conv)}
                            className={`w-full text-left p-2 rounded-md text-sm hover:bg-gray-100 transition-colors ${
                              currentConvId === conv.id ? 'bg-blue-50 border border-blue-200' : ''
                            }`}
                            data-testid={`conversation-item-${conv.id}`}
                          >
                            <p className="truncate font-medium text-gray-700">{conv.title}</p>
                            <p className="text-xs text-gray-400">{conv.message_count} msgs</p>
                          </button>
                        ))}
                      </div>
                    )}
                  </CardContent>
                </Card>
              </div>

              {/* Main Chat */}
              <Card className="flex-1">
                <CardHeader>
                  <CardTitle className="flex items-center gap-2">
                    <MessageSquare className="w-5 h-5" />
                    {currentConvId
                      ? (conversations.find(c => c.id === currentConvId)?.title || 'Chat')
                      : 'New Conversation'}
                  </CardTitle>
                  <CardDescription>Get answers grounded in course materials with citations</CardDescription>
                </CardHeader>
                <CardContent>
                  <div className="space-y-4">
                    {courses.length > 0 && !currentConvId && (
                      <div>
                        <Label>Course Context</Label>
                        <select
                          className="w-full p-2 border rounded text-sm bg-white"
                          value={selectedCourseId}
                          onChange={e => setSelectedCourseId(e.target.value)}
                          data-testid="chat-course-select"
                        >
                          <option value="">General (No Specific Course)</option>
                          {courses.map(c => (
                            <option key={c.id} value={c.id}>{c.code}: {c.name}</option>
                          ))}
                        </select>
                      </div>
                    )}
                    <div className="h-96 overflow-y-auto border rounded-lg p-4 bg-gray-50 space-y-4" data-testid="chat-messages">
                      {messages.length === 0 && (
                        <p className="text-gray-400 text-center mt-8">No messages yet. Ask a question!</p>
                      )}
                      {messages.map((msg, idx) => (
                        <div key={idx} className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}>
                          <div className={`max-w-3/4 p-3 rounded-lg ${
                            msg.role === 'user'
                              ? 'bg-blue-600 text-white'
                              : 'bg-white border shadow-sm'
                          }`}>
                            <p className="whitespace-pre-wrap" data-testid={msg.role === 'assistant' ? 'answer-text' : 'question-text'}>
                              {msg.content}
                              {msg.streaming && (
                                <span className="inline-block w-0.5 h-4 bg-gray-600 ml-0.5 animate-pulse align-middle" />
                              )}
                            </p>
                            {!msg.streaming && msg.citations && msg.citations.length > 0 && (
                              <div className="mt-2 pt-2 border-t border-gray-100">
                                <p className="text-xs font-semibold text-gray-500 mb-1">Sources</p>
                                {msg.citations.map((cit, cidx) => (
                                  <p key={cidx} className="text-xs text-gray-500 truncate max-w-xs" title={formatCitation(cit)}>
                                    {cidx + 1}. {formatCitation(cit)}
                                  </p>
                                ))}
                              </div>
                            )}
                          </div>
                        </div>
                      ))}
                      <div ref={messagesEndRef} />
                    </div>
                    <form onSubmit={handleAsk} className="flex gap-2">
                      <Input
                        value={question}
                        onChange={(e) => setQuestion(e.target.value)}
                        placeholder="Ask a question about the course materials..."
                        disabled={isStreaming}
                        data-testid="question-input"
                      />
                      <Button type="submit" disabled={isStreaming || !question.trim()} data-testid="ask-button">
                        <Send className="w-4 h-4" />
                      </Button>
                    </form>
                    {courses.length > 0 && !selectedCourseId && (
                      <p className="text-xs text-amber-600 bg-amber-50 border border-amber-200 rounded px-3 py-1.5 mt-1" data-testid="no-course-warning">
                        No course selected — answers may be limited. Select a course above for course-specific results.
                      </p>
                    )}
                  </div>
                </CardContent>
              </Card>
            </div>
          </TabsContent>

          {/* Upload Tab */}
          <TabsContent value="upload">
            <div className="space-y-4">
              <Card>
                <CardHeader>
                  <CardTitle>Upload Materials</CardTitle>
                  <CardDescription>Files are processed asynchronously — upload returns immediately</CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  {courses.length > 0 && (
                    <div>
                      <Label htmlFor="upload-course-select">Course (optional)</Label>
                      <select
                        id="upload-course-select"
                        className="w-full p-2 border rounded bg-white"
                        value={selectedCourseId}
                        onChange={e => setSelectedCourseId(e.target.value)}
                        data-testid="upload-course-select"
                      >
                        <option value="">General Knowledge Base</option>
                        {courses.map(c => (
                          <option key={c.id} value={c.id}>{c.code}: {c.name}</option>
                        ))}
                      </select>
                      <p className="text-xs text-gray-400 mt-1">Documents tagged to a course are retrieved only when that course is active in Chat.</p>
                    </div>
                  )}
                  {/* File Upload */}
                  <div>
                    <Label htmlFor="file-upload">Upload File (PDF, DOCX, PPTX, TXT)</Label>
                    <Input
                      id="file-upload"
                      type="file"
                      accept=".pdf,.docx,.pptx,.txt"
                      onChange={handleUpload}
                      disabled={loading}
                      data-testid="file-upload-input"
                    />
                    <p className="text-sm text-gray-500 mt-1">Supported: PDF, DOCX, PPTX, TXT</p>
                  </div>
                  {/* URL Ingestion */}
                  <div>
                    <Label>Ingest from URL</Label>
                    <form onSubmit={handleWebIngest} className="flex gap-2">
                      <Input
                        type="url"
                        placeholder="https://example.com/page"
                        value={webUrl}
                        onChange={e => setWebUrl(e.target.value)}
                        data-testid="web-url-input"
                      />
                      <Button type="submit" variant="outline" disabled={!webUrl.trim()} data-testid="ingest-url-btn">
                        <Link className="w-4 h-4 mr-1" /> Ingest
                      </Button>
                    </form>
                  </div>
                </CardContent>
              </Card>

              {/* Ingestion Jobs List */}
              {uploadJobs.length > 0 && (
                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-base">Ingestion Jobs</CardTitle>
                    <CardDescription>Recent processing activity</CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-3">
                    {uploadJobs.map((job, i) => (
                      <div key={job.job_id} className="border rounded-md p-3 space-y-1" data-testid={`job-item-${i}`}>
                        <div className="flex items-center justify-between">
                          <div className="flex items-center gap-2 min-w-0">
                            {job.status === 'completed' && <CheckCircle className="w-4 h-4 text-green-500 flex-shrink-0" />}
                            {job.status === 'failed' && <XCircle className="w-4 h-4 text-red-500 flex-shrink-0" />}
                            {['queued', 'processing', 'retrying'].includes(job.status) && (
                              <Loader className="w-4 h-4 text-blue-500 animate-spin flex-shrink-0" />
                            )}
                            <span className="text-sm font-medium truncate" data-testid={`job-filename-${i}`}>
                              {job.filename || job.url || 'Unknown'}
                            </span>
                          </div>
                          <span className={`text-xs px-2 py-0.5 rounded-full flex-shrink-0 ml-2 ${
                            job.status === 'completed' ? 'bg-green-100 text-green-700' :
                            job.status === 'failed' ? 'bg-red-100 text-red-700' :
                            job.status === 'retrying' ? 'bg-yellow-100 text-yellow-700' :
                            'bg-blue-100 text-blue-700'
                          }`} data-testid={`job-status-${i}`}>
                            {job.status}
                          </span>
                        </div>
                        {/* Progress bar */}
                        {job.status !== 'failed' && (
                          <div className="w-full bg-gray-100 rounded-full h-1.5">
                            <div
                              className={`h-1.5 rounded-full transition-all duration-500 ${
                                job.status === 'completed' ? 'bg-green-500' : 'bg-blue-500'
                              }`}
                              style={{ width: `${job.progress || 0}%` }}
                              data-testid={`job-progress-${i}`}
                            />
                          </div>
                        )}
                        <div className="flex items-center justify-between text-xs text-gray-500">
                          <span data-testid={`job-step-${i}`}>{job.current_step}</span>
                          {job.chunks_created != null && (
                            <span>{job.chunks_created} chunks</span>
                          )}
                          {job.error && (
                            <span className="text-red-500 truncate max-w-xs" title={job.error}>{job.error}</span>
                          )}
                        </div>
                      </div>
                    ))}
                  </CardContent>
                </Card>
              )}
            </div>
          </TabsContent>

          {/* Documents Tab */}
          <TabsContent value="docs">
            <Card>
              <CardHeader>
                <CardTitle>Uploaded Documents</CardTitle>
                <CardDescription>
                  {documents.length} documents in knowledge base
                  {user.role === 'student' && (
                    <span className="ml-2 text-xs text-orange-600">(Students can view only - Professor role needed to delete)</span>
                  )}
                </CardDescription>
              </CardHeader>
              <CardContent>
                {documents.length === 0 ? (
                  <p className="text-gray-400">No documents uploaded yet</p>
                ) : (
                  <div className="space-y-2">
                    {documents.map((doc, idx) => (
                      <div key={idx} className="p-3 border rounded-lg flex justify-between items-center gap-4" data-testid={`document-${idx}`}>
                        <div className="flex-1 min-w-0">
                          <p className="font-medium truncate">{doc.filename}</p>
                          <p className="text-sm text-gray-500">
                            {doc.source_type} • {doc.total_chunks} chunks • {doc.status}
                          </p>
                        </div>
                        {user.role === 'professor' ? (
                          <Button 
                            variant="destructive" 
                            size="sm"
                            onClick={() => handleDeleteDocument(doc.id, doc.filename)}
                            data-testid={`delete-doc-${idx}`}
                            className="flex-shrink-0"
                          >
                            <Trash2 className="w-4 h-4 mr-1" />
                            Delete
                          </Button>
                        ) : (
                          <div className="text-xs text-gray-400 flex-shrink-0">View only</div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>
          </TabsContent>

          {/* Admin Tab */}
          {user.role === 'professor' && (
            <TabsContent value="admin">
              <div className="grid gap-4 md:grid-cols-2">
                <Card>
                  <CardHeader>
                    <CardTitle>Statistics</CardTitle>
                  </CardHeader>
                  <CardContent>
                    {stats ? (
                      <div className="space-y-2">
                        <p>Total Queries: <strong>{stats.total_queries}</strong></p>
                        <p>Queries Today: <strong>{stats.queries_today}</strong></p>
                        <p>Avg Latency: <strong>{stats.avg_latency_ms}ms</strong></p>
                        <p>Not Found Rate: <strong>{stats.not_found_rate}%</strong></p>
                      </div>
                    ) : (
                      <p className="text-gray-400">Loading...</p>
                    )}
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader>
                    <CardTitle>Admin Actions</CardTitle>
                  </CardHeader>
                  <CardContent>
                    <Button onClick={handleReset} variant="destructive" className="w-full" data-testid="reset-button">
                      <Trash2 className="w-4 h-4 mr-2" />
                      Reset Knowledge Base
                    </Button>
                  </CardContent>
                </Card>

                <Card className="md:col-span-2">
                  <CardHeader>
                    <CardTitle className="flex items-center gap-2">
                      <BookOpenCheck className="w-5 h-5" />
                      Courses
                    </CardTitle>
                    <CardDescription>Create and manage courses for multi-tenant retrieval</CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-4">
                    <form onSubmit={handleCreateCourse} className="space-y-2">
                      <div className="flex gap-2">
                        <Input
                          placeholder="Course Name"
                          value={newCourseForm.name}
                          onChange={e => setNewCourseForm(p => ({ ...p, name: e.target.value }))}
                          required
                          data-testid="course-name-input"
                        />
                        <Input
                          placeholder="Code (e.g. CS101)"
                          className="w-40"
                          value={newCourseForm.code}
                          onChange={e => setNewCourseForm(p => ({ ...p, code: e.target.value }))}
                          required
                          data-testid="course-code-input"
                        />
                      </div>
                      <Textarea
                        placeholder="Description (optional)"
                        value={newCourseForm.description}
                        onChange={e => setNewCourseForm(p => ({ ...p, description: e.target.value }))}
                        rows={2}
                      />
                      <Button type="submit" className="w-full" data-testid="create-course-btn">
                        <Plus className="w-4 h-4 mr-1" /> Create Course
                      </Button>
                    </form>
                    {courses.length === 0 ? (
                      <p className="text-sm text-gray-400">No courses yet. Create your first course above.</p>
                    ) : (
                      <div className="space-y-2">
                        {courses.map((c, i) => (
                          <div key={c.id} className="border rounded-md" data-testid={`course-item-${i}`}>
                            <div className="flex items-center justify-between p-3">
                              <div className="flex-1">
                                <span className="font-medium text-gray-800">{c.name}</span>
                                <span className="ml-2 px-1.5 py-0.5 bg-gray-100 text-gray-600 text-xs rounded">{c.code}</span>
                                {c.description && <p className="text-xs text-gray-400 mt-0.5">{c.description}</p>}
                              </div>
                              <Button 
                                variant="outline" 
                                size="sm"
                                onClick={() => toggleEnrollmentPanel(c)}
                                data-testid={`manage-enrollment-${i}`}
                              >
                                {selectedCourseForEnrollment?.id === c.id ? 'Hide' : 'Manage'} Enrollment
                              </Button>
                            </div>
                            
                            {/* Enrollment Panel */}
                            {selectedCourseForEnrollment?.id === c.id && (
                              <div className="border-t p-3 bg-gray-50 space-y-3">
                                {/* Add Student Form */}
                                <div>
                                  <Label className="text-sm font-medium mb-2">Enroll Student</Label>
                                  <div className="flex gap-2">
                                    <Input
                                      type="email"
                                      placeholder="student@email.com"
                                      value={enrollmentEmail}
                                      onChange={(e) => setEnrollmentEmail(e.target.value)}
                                      className="flex-1"
                                      data-testid="enrollment-email-input"
                                    />
                                    <Button 
                                      onClick={() => handleEnrollStudent(c.id)}
                                      size="sm"
                                      data-testid="enroll-student-btn"
                                    >
                                      <Plus className="w-4 h-4 mr-1" /> Enroll
                                    </Button>
                                  </div>
                                </div>

                                {/* Enrolled Students List */}
                                <div>
                                  <Label className="text-sm font-medium mb-2">
                                    Enrolled Students ({enrollments[c.id]?.length || 0})
                                  </Label>
                                  {(!enrollments[c.id] || enrollments[c.id].length === 0) ? (
                                    <p className="text-xs text-gray-400">No students enrolled yet</p>
                                  ) : (
                                    <div className="space-y-1 max-h-48 overflow-y-auto">
                                      {enrollments[c.id].map((student, idx) => (
                                        <div 
                                          key={student.email} 
                                          className="flex items-center justify-between p-2 bg-white border rounded text-sm"
                                          data-testid={`enrolled-student-${idx}`}
                                        >
                                          <div>
                                            <div className="font-medium">{student.full_name}</div>
                                            <div className="text-xs text-gray-500">{student.email}</div>
                                          </div>
                                          <Button
                                            variant="ghost"
                                            size="sm"
                                            onClick={() => handleUnenrollStudent(c.id, student.email)}
                                            className="text-red-600 hover:text-red-700 hover:bg-red-50"
                                            data-testid={`unenroll-student-${idx}`}
                                          >
                                            <Trash2 className="w-3 h-3" />
                                          </Button>
                                        </div>
                                      ))}
                                    </div>
                                  )}
                                </div>
                              </div>
                            )}
                          </div>
                        ))}
                      </div>
                    )}
                  </CardContent>
                </Card>
              </div>
            </TabsContent>
          )}
        </Tabs>
      </div>
    </div>
  );
}

export default App;
