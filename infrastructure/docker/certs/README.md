# Extra build-time root certificates

Leave this folder empty unless HTTPS is intercepted on your network (for example by an
antivirus web shield). In that case put the interception root, as PEM `*.crt`, in a git-ignored
folder and point `PROJECT28_EXTRA_CA_DIR` at it (see docs/deployment/LOCAL.md). The
certificates are mounted only while dependencies download; they are not copied into the image.
