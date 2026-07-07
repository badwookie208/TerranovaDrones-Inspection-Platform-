import { Image, type ImageStyle, type StyleProp } from 'react-native';

// The Terranova Drones app badge (drone mark on the blue gradient). Square, so
// `contain` at any size stays centered.
import logo from '../../assets/icon.png';

/** Brand logo. `size` is the square box it fits within (the mark is centered
 * inside its transparent padding). */
export function Logo({
  size = 120,
  style,
}: {
  size?: number;
  style?: StyleProp<ImageStyle>;
}) {
  return (
    <Image
      source={logo}
      resizeMode="contain"
      accessibilityRole="image"
      accessibilityLabel="Terranova Drones"
      style={[{ width: size, height: size }, style]}
    />
  );
}
