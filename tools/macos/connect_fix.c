/*
 * Webots R2025a on macOS 15.8, 26.7 and later.
 *
 * Before listening on its port (1234 by default) Webots tries a connection to localhost on it
 * and takes the port as busy if it succeeds (src/webots/gui/WbTcpServer.cpp). Qt 6.5.3, inside
 * Webots, connects without blocking and then calls connect() again to learn the result
 * (qnativesocketengine_unix.cpp): EISCONN means connected. Up to macOS 15.7 a refused
 * connection answered EINVAL there; from 15.8 and 26.7 it answers EISCONN, while SO_ERROR
 * still holds ECONNREFUSED. So Webots finds every port busy ("failed to open TCP server in
 * the port range [1234-1244]") and quits. Seen on the GitHub runners in December 2026; Ruby
 * fixed the same thing (bug #22223) by reading SO_ERROR.
 *
 * scripts/match.py builds this library (macOS only) and starts Webots with it in
 * DYLD_INSERT_LIBRARIES: connect() gives the real error when it says EISCONN for a socket that
 * is not connected. Nothing else changes, and only in Webots: once loaded, the library takes
 * itself out of the environment, so what Webots starts does not get it (the controllers, and
 * `bash -c "otool -l ..."` that Webots runs on each controller: otool is arm64e, a library
 * that is not would stop it at once).
 */
#include <errno.h>
#include <stdlib.h>
#include <sys/socket.h>

static int icaro_connect(int s, const struct sockaddr *address, socklen_t length) {
  const int result = connect(s, address, length);  // the real connect(): not interposed here
  if (result == -1 && errno == EISCONN) {
    int error = 0;
    socklen_t size = sizeof error;
    struct sockaddr_storage peer;
    socklen_t peer_size = sizeof peer;
    if (getsockopt(s, SOL_SOCKET, SO_ERROR, &error, &size) == 0 && error != 0) {
      errno = error;  // ECONNREFUSED: Qt then tries the next address or reports the port free
      return -1;
    }
    if (getpeername(s, (struct sockaddr *)&peer, &peer_size) == -1) {
      errno = ECONNREFUSED;  // not connected after all
      return -1;
    }
    errno = EISCONN;  // really connected
  }
  return result;
}

// Loaded into this process already: the programs Webots starts inherit its environment.
__attribute__((constructor)) static void icaro_only_in_webots(void) {
  unsetenv("DYLD_INSERT_LIBRARIES");
}

// dyld interposing: every call to connect() in the process goes to icaro_connect().
struct interpose {
  const void *replacement;
  const void *original;
};
__attribute__((used, section("__DATA,__interpose"))) static const struct interpose interposers[] = {
  {(const void *)icaro_connect, (const void *)connect}};
