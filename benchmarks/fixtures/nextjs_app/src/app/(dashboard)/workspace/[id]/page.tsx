import { queryById } from '../../../../lib/db';

export default async function DashboardPage({ params }: { params: { id: string } }) {
  const record = await queryById('dashboards', params.id);
  return record ? `Dashboard ${record.id}` : 'Not found';
}
