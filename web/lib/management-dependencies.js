import {
  addMemberToCourse,
  createCourseWithTeacher,
  findMembership,
  removeCourseMember,
} from "./courses.js";
import { getCurrentUser } from "./current-user.js";
import { getDatabase, withDatabaseConnection } from "./database.js";
import {
  deleteUpload,
  findUploadForTeacher,
  finishUploadAsLecture,
  startOrResumeUpload,
} from "./lecture-uploads.js";
import { requestLectureProcessing, startProcessingWithoutFailing } from "./processing-queue.js";
import { readAdminEmails, readProcessingQueueUrl, readStorageRoot } from "./settings.js";
import {
  appendToFile,
  moveWithinStorage,
  readFileSize,
  readFirstBytes,
  removeStoredFile,
} from "./storage.js";

export function startLectureProcessing() {
  return startProcessingWithoutFailing(() =>
    requestLectureProcessing({ queueUrl: readProcessingQueueUrl() }),
  );
}

function findMembershipInDatabase(userId, courseId) {
  return findMembership(getDatabase(), userId, courseId);
}

export function courseCreationDependencies() {
  return {
    getCurrentUser,
    adminEmails: readAdminEmails(),
    createCourse: (course) =>
      withDatabaseConnection((connection) => createCourseWithTeacher(connection, course)),
  };
}

export function memberManagementDependencies() {
  return {
    getCurrentUser,
    findMembership: findMembershipInDatabase,
    addMember: (courseId, member) => addMemberToCourse(getDatabase(), courseId, member),
    removeMember: (courseId, userId) => removeCourseMember(getDatabase(), courseId, userId),
  };
}

export function lectureUploadDependencies() {
  return {
    getCurrentUser,
    findMembership: findMembershipInDatabase,
    store: {
      startOrResumeUpload: (options) => startOrResumeUpload(getDatabase(), options),
      findUploadForTeacher: (userId, uploadId) =>
        findUploadForTeacher(getDatabase(), userId, uploadId),
      deleteUpload: (uploadId) => deleteUpload(getDatabase(), uploadId),
      finishUploadAsLecture: (options) =>
        withDatabaseConnection((connection) => finishUploadAsLecture(connection, options)),
    },
    files: { readFileSize, appendToFile, moveWithinStorage, removeStoredFile, readFirstBytes },
    storageRoot: readStorageRoot(),
    startProcessing: startLectureProcessing,
  };
}
