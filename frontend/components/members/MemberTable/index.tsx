import type { Member } from "@/lib/api";
import MemberAvatar from "@/components/ui/MemberAvatar";
import Pagination from "@/components/ui/Pagination";
import Table from "@/components/ui/Table";
import { ConflictMarker } from "@/components/ui/ConflictMarker";
import styles from "../MembersView/MembersView.module.css";

export default function MemberTable({
  members,
  loading,
  listError,
  skip,
  total,
  limit,
  onPageChange,
  onOpenDetails,
}: {
  members: Member[];
  loading: boolean;
  listError: string | null;
  skip: number;
  total: number;
  limit: number;
  onPageChange: (newSkip: number) => void;
  onOpenDetails: (member: Member) => void;
}) {
  return (
    <section>
      {loading ? (
        <p className={styles.emptyState} role="status">Loading member records…</p>
      ) : listError ? (
        <p className={styles.emptyState} role="alert">Unable to load members.</p>
      ) : members.length === 0 ? (
        <p className={styles.emptyState}>No matching records found.</p>
      ) : (
        <>
          <Table>
            <thead>
              <tr className={styles.memberTableHead}>
                <th scope="col">PSN</th>
                <th scope="col">Name</th>
                <th scope="col" aria-label="Actions"></th>
              </tr>
            </thead>
            <tbody>
              {members.map((m) => (
                <tr key={m.id} className={styles.memberRow}>
                  <td className={styles.psn}>{m.psn?.replace(/^MCT-/, "") ?? "—"}</td>
                  <td>
                    <span className={styles.identity}>
                      <MemberAvatar
                        memberId={m.id}
                        hasPhoto={m.has_photo}
                        lastName={m.last_name}
                        name={m.name}
                        size={28}
                      />
                      <span className={styles.identityName}>{m.name}</span>
                    </span>
                    {/* A conflicted member's record stays in the list --
                        this officer just isn't the one who may change it. */}
                    {m.conflicted && (
                      <div className={styles.conflict}>
                        <ConflictMarker />
                      </div>
                    )}
                  </td>
                  {/* The rest of the record, and every action on it, lives in
                      the details modal behind this link. */}
                  <td className={styles.detailsCell}>
                    <button type="button" className={`btn btn-secondary ${styles.detailsButton}`} onClick={() => onOpenDetails(m)}>
                      Details
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </Table>
          <Pagination skip={skip} limit={limit} total={total} onChange={onPageChange} />
        </>
      )}
    </section>
  );
}
