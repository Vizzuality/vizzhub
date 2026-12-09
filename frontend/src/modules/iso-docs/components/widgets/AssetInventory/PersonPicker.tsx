import { NamePicker, type UserPickerProps } from '../../UserPicker';
import { useAssetPeople } from '../../../hooks/useAssetInventory';

/**
 * Holder picker fed by the asset inventory people endpoint: open to ISO editors (not only
 * admins), active users only, and names spelled exactly as the backend validates them.
 */
export function PersonPicker(props: UserPickerProps): JSX.Element {
  const { data: names = [] } = useAssetPeople();
  return <NamePicker {...props} names={names} />;
}
