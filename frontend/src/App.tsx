import { useEffect, useState } from "react";
import { listAreas, listCourses } from "./api";
import Sidebar from "./components/Sidebar";
import CourseTabs from "./components/course/CourseTabs";
import { ensureStudent } from "./student";
import type { AreaOut, CourseOut } from "./types";

export default function App() {
  const [studentId, setStudentId] = useState<string | null>(null);
  const [areas, setAreas] = useState<AreaOut[]>([]);
  const [courses, setCourses] = useState<CourseOut[]>([]);
  const [selectedCourseId, setSelectedCourseId] = useState<string | null>(null);

  useEffect(() => {
    ensureStudent().then(setStudentId);
    refresh();
  }, []);

  function refresh() {
    listAreas().then(setAreas);
    listCourses().then((cs) => {
      setCourses(cs);
      setSelectedCourseId((prev) => prev ?? cs[0]?.id ?? null);
    });
  }

  const selectedCourse = courses.find((c) => c.id === selectedCourseId) ?? null;

  if (!studentId) {
    return <div className="flex h-screen items-center justify-center text-ink-400">Caricamento...</div>;
  }

  return (
    <div className="flex h-screen bg-ink-950">
      <Sidebar
        areas={areas}
        courses={courses}
        selectedCourseId={selectedCourseId}
        onSelectCourse={setSelectedCourseId}
        onChanged={refresh}
      />
      {selectedCourse ? (
        <CourseTabs course={selectedCourse} studentId={studentId} />
      ) : (
        <div className="flex flex-1 items-center justify-center text-ink-400">
          Crea una materia dalla sidebar per iniziare.
        </div>
      )}
    </div>
  );
}
