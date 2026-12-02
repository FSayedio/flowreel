# Test data

These files are written by hand. They are not real traffic.

- Every address comes from the ranges reserved for documentation
  (192.0.2.0/24, 198.51.100.0/24 and 203.0.113.0/24, RFC 5737).
- Every server name ends in `.example`, which is reserved (RFC 2606).
- Application names such as `ExampleVideo` are made up.

`flows_new.csv` and `flows_old.csv` use the two column naming styles that
different nDPI releases have used for ndpiReader's flow CSV.

`flows_ndpi_6_0.csv` keeps the exact header that `ndpiReader -C` from nDPI 6.0
writes (pipe-delimited, 82 columns) and the shape of three of its rows. The
addresses, names, application labels and user agent were replaced with the
reserved values above.
