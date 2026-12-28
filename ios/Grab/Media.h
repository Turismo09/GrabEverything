#import <Foundation/Foundation.h>

// python calls these, see phone/apple.py
int GrabProbe(const char *path, char *out, int size);
int GrabFrame(const char *path, double at, const char *out);
int GrabStart(const char *todo);
double GrabPoll(int job, char *said, int size);
void GrabCancel(int job);
