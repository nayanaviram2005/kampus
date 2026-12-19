import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth } from "./lib/auth";
import { LangProvider } from "./lib/i18n";
import { ToastProvider } from "./ui/ui";
import { AskHost } from "./ui/ask";
import { Shell } from "./ui/Shell";
import { AcademicSetup, EnterMarks, MyAttendance, MyMarksPage, Teach, TeachClass } from "./pages/academics";
import { RolesAdmin } from "./pages/admin";
import { AdminClubs, ClubManage, Clubs, PostSignups } from "./pages/clubs";
import { Assignments, CalendarPage, Exams, HallTicket, LeavePage, Library, LostFound, Mess, Placements, ResultsPage, Timetable } from "./pages/life";
import { ClassTools, ExamAdmin, ExamDetail, GradeAssignment, LeaveDecisions, LibraryDesk, MessManage, PlacementApplicants, PlacementsAdmin } from "./pages/life-staff";
import { OffboardDesk, Colleges, ProcurementDesk, DisciplineDesk, DisciplinePage, DuplicateStudents, ReadingSeats, StaffToday, LendRole, CoverDesk, Overview, PlacementProfilePage, OffersDesk, OffersPage, UpkeepDesk, IncidentDesk, AdmissionsDesk, ApplyPage, LabsDesk, LabsPage, SupportDesk, SupportPage, ProjectsGuide, ProjectsPage, CounsellingDesk, PayslipDesk, Payslips, Directory, ConvocationDesk, ConvocationPage, ServiceBook, ServiceBookDesk, AskPage, EnquiryDesk, AppraisalPage, SyllabusPage, ActivitiesDesk, ActivitiesPage, AwayToday, LeaveBalance, ResearchPage, RoundsPage, AlumniDesk, BookPage, DutiesPage, ElectivesDesk, ElectivesPage, SeatingDesk, FeedbackDesk, FeedbackPage, HealthDesk, HealthPage, HostelDesk, HostelPage, MentorsPage, MyDay, ParentLinks, ParentView, Reminders, StoresDesk, VenueDesk } from "./pages/ops";
import { ChargesPage, ExamBacks, ExamCell, ExamCellRechecks, ExamRecheck, IdCard, IdCheck, RatesPage, SearchPage, SectionPage, SectionsHub, SystemPage, Wallet } from "./pages/sections";
import { PrivacyPage, Safety, StaffData, StaffSafety, Visitors } from "./pages/safety";
import { Forum, ForumNew, ForumPost, GrievanceInbox, PrivateReport, PrivateReportDetail, Reports } from "./pages/community";
import { StaffTransport, Transport, Counter, Signing, Fees, Gateway, More, NewFinance } from "./pages/services";
import { Activate, ChangePassword, Guardian, Home, Inbox, Login, NoticeList, NoticeRead, Verify } from "./pages/general";
import { NewCertificate, NewComplaint, NewPass, RequestDetail, RequestList } from "./pages/requests";
import { PhoneSim, Profile } from "./pages/more";
import { GateScan, StaffDashboard, StaffNotices, StaffQueue } from "./pages/staff";

function Gate({ staff, children }: { staff?: boolean; children: JSX.Element }) {
  const { me } = useAuth();
  if (me?.must_change_password) return <ChangePassword />;
  if (staff && me?.kind !== "staff") return <Navigate to="/" replace />;
  if (!staff && me?.kind === "staff") return <Navigate to="/staff" replace />;
  return children;
}

function Landing() {
  return (
    <Gate>
      <Home />
    </Gate>
  );
}

export default function App() {
  return (
    <LangProvider>
      <ToastProvider>
      <AskHost />
        <AuthProvider>
          <BrowserRouter>
            <Routes>
              <Route path="/login" element={<Login />} />
              <Route path="/activate" element={<Activate />} />
              <Route path="/verify/:code" element={<Verify />} />
              <Route path="/g/:token" element={<Guardian />} />
              <Route path="/parent/:secret" element={<ParentView />} />
              <Route path="/ask" element={<AskPage />} />
              <Route path="/apply" element={<ApplyPage />} />
              <Route path="/sms" element={<PhoneSim />} />
              <Route path="/pay/:id" element={<Gateway />} />
              <Route element={<Shell />}>
                <Route path="/" element={<Landing />} />
                <Route path="/gate" element={<RequestList kind="gate" />} />
                <Route path="/gate/new" element={<NewPass />} />
                <Route path="/gate/:ref" element={<RequestDetail kind="gate" />} />
                <Route path="/complaints" element={<RequestList kind="complaints" />} />
                <Route path="/complaints/new" element={<NewComplaint />} />
                <Route path="/complaints/:ref" element={<RequestDetail kind="complaints" />} />
                <Route path="/certificates" element={<RequestList kind="certificates" />} />
                <Route path="/certificates/new" element={<NewCertificate />} />
                <Route path="/certificates/:ref" element={<RequestDetail kind="certificates" />} />
                <Route path="/notices" element={<NoticeList />} />
                <Route path="/notices/:id" element={<NoticeRead />} />
                <Route path="/inbox" element={<Inbox />} />
                <Route path="/more" element={<More />} />
                <Route path="/attendance" element={<MyAttendance />} />
                <Route path="/marks" element={<MyMarksPage />} />
                <Route path="/clubs" element={<Clubs />} />
                <Route path="/sections" element={<SectionsHub />} />
                <Route path="/id-card" element={<IdCard />} />
                <Route path="/my-day" element={<MyDay />} />
                <Route path="/reminders" element={<Reminders />} />
                <Route path="/hostel" element={<HostelPage />} />
                <Route path="/book" element={<BookPage />} />
                <Route path="/health" element={<HealthPage />} />
                <Route path="/mentors" element={<MentorsPage />} />
                <Route path="/directory" element={<Directory />} />
                <Route path="/convocation" element={<ConvocationPage />} />
                <Route path="/projects" element={<ProjectsPage />} />
                <Route path="/offers" element={<OffersPage />} />
                <Route path="/placement-profile" element={<PlacementProfilePage />} />
                <Route path="/labs" element={<LabsPage />} />
                <Route path="/support" element={<SupportPage />} />
                <Route path="/feedback" element={<FeedbackPage />} />
                <Route path="/parent-links" element={<ParentLinks />} />
                <Route path="/electives" element={<ElectivesPage />} />
                <Route path="/activities" element={<ActivitiesPage />} />
                <Route path="/subjects/:id/syllabus" element={<SyllabusPage />} />
                <Route path="/staff/admissions" element={<Gate staff><AdmissionsDesk /></Gate>} />
                <Route path="/staff/incidents" element={<Gate staff><IncidentDesk /></Gate>} />
                <Route path="/staff/upkeep" element={<Gate staff><UpkeepDesk /></Gate>} />
                <Route path="/staff/offers" element={<Gate staff><OffersDesk /></Gate>} />
                <Route path="/staff/overview" element={<Gate staff><Overview /></Gate>} />
                <Route path="/staff/cover" element={<Gate staff><CoverDesk /></Gate>} />
                <Route path="/discipline" element={<DisciplinePage />} />
                <Route path="/staff/discipline" element={<Gate staff><DisciplineDesk /></Gate>} />
                <Route path="/staff/procurement" element={<Gate staff><ProcurementDesk /></Gate>} />
                <Route path="/staff/colleges" element={<Gate staff><Colleges /></Gate>} />
                <Route path="/staff/offboard" element={<Gate staff><OffboardDesk /></Gate>} />
                <Route path="/staff/duplicates" element={<Gate staff><DuplicateStudents /></Gate>} />
                <Route path="/staff/reading" element={<Gate staff><ReadingSeats /></Gate>} />
                <Route path="/staff/today" element={<Gate staff><StaffToday /></Gate>} />
                <Route path="/staff/lend" element={<Gate staff><LendRole /></Gate>} />
                <Route path="/staff/enquiries" element={<Gate staff><EnquiryDesk /></Gate>} />
                <Route path="/staff/appraisal" element={<Gate staff><AppraisalPage /></Gate>} />
                <Route path="/placements/:id/rounds" element={<RoundsPage />} />
                <Route path="/staff/placements/:id/rounds" element={<Gate staff><RoundsPage staff /></Gate>} />
                <Route path="/staff/activities" element={<Gate staff><ActivitiesDesk /></Gate>} />
                <Route path="/staff/research" element={<Gate staff><ResearchPage /></Gate>} />
                <Route path="/staff/service-book" element={<Gate staff><ServiceBook /></Gate>} />
                <Route path="/staff/payslips" element={<Gate staff><Payslips /></Gate>} />
                <Route path="/staff/payslip-desk" element={<Gate staff><PayslipDesk /></Gate>} />
                <Route path="/staff/counselling" element={<Gate staff><CounsellingDesk /></Gate>} />
                <Route path="/staff/hr-book" element={<Gate staff><ServiceBookDesk /></Gate>} />
                <Route path="/staff/leave-balance" element={<Gate staff><LeaveBalance /></Gate>} />
                <Route path="/staff/away" element={<Gate staff><AwayToday /></Gate>} />
                <Route path="/staff/electives" element={<Gate staff><ElectivesDesk /></Gate>} />
                <Route path="/staff/seating" element={<Gate staff><SeatingDesk /></Gate>} />
                <Route path="/staff/duties" element={<Gate staff><DutiesPage /></Gate>} />
                <Route path="/staff/hostel" element={<Gate staff><HostelDesk /></Gate>} />
                <Route path="/staff/venues" element={<Gate staff><VenueDesk /></Gate>} />
                <Route path="/staff/stores" element={<Gate staff><StoresDesk /></Gate>} />
                <Route path="/staff/health" element={<Gate staff><HealthDesk /></Gate>} />
                <Route path="/staff/support" element={<Gate staff><SupportDesk /></Gate>} />
                <Route path="/staff/labs" element={<Gate staff><LabsDesk /></Gate>} />
                <Route path="/staff/projects" element={<Gate staff><ProjectsGuide /></Gate>} />
                <Route path="/staff/convocation" element={<Gate staff><ConvocationDesk /></Gate>} />
                <Route path="/staff/alumni" element={<Gate staff><AlumniDesk /></Gate>} />
                <Route path="/staff/feedback" element={<Gate staff><FeedbackDesk /></Gate>} />
                <Route path="/staff/id-check" element={<Gate staff><IdCheck /></Gate>} />
                <Route path="/wallet" element={<Wallet />} />
                <Route path="/search" element={<SearchPage />} />
                <Route path="/section/:key" element={<SectionPage />} />
                <Route path="/accounts/charges" element={<ChargesPage />} />
                <Route path="/reading" element={<ReadingSeats />} />
                <Route path="/exams/backs" element={<ExamBacks />} />
                <Route path="/exams/recheck" element={<ExamRecheck />} />
                <Route path="/staff/exam-cell" element={<Gate staff><ExamCell /></Gate>} />
                <Route path="/staff/exam-cell/rechecks" element={<Gate staff><ExamCellRechecks /></Gate>} />
                <Route path="/staff/rates" element={<Gate staff><RatesPage /></Gate>} />
                <Route path="/staff/system" element={<Gate staff><SystemPage /></Gate>} />
                <Route path="/timetable" element={<Timetable />} />
                <Route path="/assignments" element={<Assignments />} />
                <Route path="/leave" element={<LeavePage />} />
                <Route path="/exams" element={<Exams />} />
                <Route path="/exams/:id/ticket" element={<HallTicket />} />
                <Route path="/results" element={<ResultsPage />} />
                <Route path="/mess" element={<Mess />} />
                <Route path="/library" element={<Library />} />
                <Route path="/lost-found" element={<LostFound />} />
                <Route path="/placements" element={<Placements />} />
                <Route path="/calendar" element={<CalendarPage />} />
                <Route path="/staff/teach/:id/tools" element={<Gate staff><ClassTools /></Gate>} />
                <Route path="/staff/assignment/:id" element={<Gate staff><GradeAssignment /></Gate>} />
                <Route path="/staff/leave" element={<Gate staff><LeaveDecisions /></Gate>} />
                <Route path="/staff/exams" element={<Gate staff><ExamAdmin /></Gate>} />
                <Route path="/staff/exams/:id" element={<Gate staff><ExamDetail /></Gate>} />
                <Route path="/staff/mess" element={<Gate staff><MessManage /></Gate>} />
                <Route path="/staff/library" element={<Gate staff><LibraryDesk /></Gate>} />
                <Route path="/staff/placements" element={<Gate staff><PlacementsAdmin /></Gate>} />
                <Route path="/staff/placements/:id" element={<Gate staff><PlacementApplicants /></Gate>} />
                <Route path="/clubs/:id/manage" element={<ClubManage />} />
                <Route path="/clubs/post/:id" element={<PostSignups />} />
                <Route path="/staff/teach" element={<Gate staff><Teach /></Gate>} />
                <Route path="/staff/teach/:id" element={<Gate staff><TeachClass /></Gate>} />
                <Route path="/staff/marks/:id" element={<Gate staff><EnterMarks /></Gate>} />
                <Route path="/staff/setup" element={<Gate staff><AcademicSetup /></Gate>} />
                <Route path="/staff/clubs" element={<Gate staff><AdminClubs /></Gate>} />
                <Route path="/staff/roles" element={<Gate staff><RolesAdmin /></Gate>} />
                <Route path="/fees" element={<Fees />} />
                <Route path="/finance" element={<RequestList kind="finance" />} />
                <Route path="/finance/new" element={<NewFinance />} />
                <Route path="/finance/:ref" element={<RequestDetail kind="finance" />} />
                <Route path="/staff/finance" element={<Gate staff><RequestList kind="finance" staff /></Gate>} />
                <Route path="/staff/signing" element={<Gate staff><Signing /></Gate>} />
                <Route path="/forum" element={<Forum />} />
                <Route path="/forum/new" element={<ForumNew />} />
                <Route path="/forum/:id" element={<ForumPost />} />
                <Route path="/report" element={<PrivateReport />} />
                <Route path="/report/:ref" element={<PrivateReportDetail />} />
                <Route path="/staff/forum" element={<Gate staff><Forum staff /></Gate>} />
                <Route path="/staff/forum/reports" element={<Gate staff><Reports /></Gate>} />
                <Route path="/staff/forum/:id" element={<Gate staff><ForumPost staff /></Gate>} />
                <Route path="/staff/grievances" element={<Gate staff><GrievanceInbox /></Gate>} />
                <Route path="/staff/grievances/:ref" element={<Gate staff><PrivateReportDetail staff /></Gate>} />
                <Route path="/safety" element={<Safety />} />
                <Route path="/privacy" element={<PrivacyPage />} />
                <Route path="/visitors" element={<Visitors />} />
                <Route path="/staff/safety" element={<Gate staff><StaffSafety /></Gate>} />
                <Route path="/staff/data" element={<Gate staff><StaffData /></Gate>} />
                <Route path="/transport" element={<Transport />} />
                <Route path="/staff/transport" element={<Gate staff><StaffTransport /></Gate>} />
                <Route path="/staff/counter" element={<Gate staff><Counter /></Gate>} />
                <Route path="/me" element={<Profile />} />
                <Route path="/staff" element={<Gate staff><StaffDashboard /></Gate>} />
                <Route path="/staff/queue" element={<Gate staff><StaffQueue /></Gate>} />
                <Route path="/staff/notices" element={<Gate staff><StaffNotices /></Gate>} />
                <Route path="/staff/scan" element={<Gate staff><GateScan /></Gate>} />
              </Route>
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </BrowserRouter>
        </AuthProvider>
      </ToastProvider>
    </LangProvider>
  );
}
